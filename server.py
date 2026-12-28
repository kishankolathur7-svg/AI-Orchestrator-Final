"""Authenticated hosted entry point. Never expose app.py directly to the Internet."""
import asyncio, collections, contextlib, hmac, json, mimetypes, os, pathlib, secrets, threading, time, urllib.parse
from dataclasses import dataclass
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse, Response, RedirectResponse, FileResponse
from starlette.concurrency import run_in_threadpool
from nexus.accounts import Accounts,QuotaError
from nexus.instance import InstanceLock
from nexus.postgres import PostgresStore
from nexus.store import Store
from nexus.hosted_gateway import HostedGateway,InferenceGate,RouteHealth
from nexus.hosted_openvino import HostedOpenVINOConfig,HostedOpenVINO
from nexus.hosted_remote import RemoteGPUConfig,RemoteGPU
from nexus.service import Nexus

WEB=pathlib.Path(__file__).resolve().parent/"web"
COOKIE="nexus_session"
@dataclass(frozen=True)
class Config:
    root:pathlib.Path
    url:str
    key:str
    origin:str
    dev:bool=False
    openvino:HostedOpenVINOConfig|None=None
    remote_gpu:RemoteGPUConfig|None=None
    @classmethod
    def from_env(cls):
        dev=os.getenv("NEXUS_DEV_MODE","").lower()=="true"
        origin=os.getenv("NEXUS_PUBLIC_ORIGIN","").rstrip("/")
        parsed=urllib.parse.urlsplit(origin)
        if not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:raise ValueError("Set NEXUS_PUBLIC_ORIGIN to the exact public HTTPS origin.")
        if dev:
            if parsed.scheme!="http" or parsed.hostname not in {"localhost","127.0.0.1"}:raise ValueError("Dev mode requires a loopback HTTP origin.")
        elif parsed.scheme!="https":raise ValueError("HTTPS public origin required.")
        url=os.getenv("DATABASE_URL","")
        if not dev and not url:raise ValueError("DATABASE_URL is required in production.")
        if url and not url.startswith(("postgresql://","postgres://")):raise ValueError("Expected a PostgreSQL URL.")
        if not dev:
            # Neon copies commonly use sslmode=require. Strengthen those standard
            # URLs to verify-full, with a trusted cross-platform root CA bundle.
            # Never log the URL or downgrade explicitly configured verification.
            parsed_db=urllib.parse.urlsplit(url)
            options=urllib.parse.parse_qs(parsed_db.query,keep_blank_values=True)
            host=parsed_db.hostname or ""
            mode=options.get("sslmode",[])
            if (host.endswith(".neon.tech") and "," not in host and
                not {"host","hostaddr","service"}.intersection(options) and
                mode in ([],["require"],["verify-full"])):
                import certifi
                pairs=urllib.parse.parse_qsl(parsed_db.query,keep_blank_values=True)
                pairs=[(k,v) for k,v in pairs if k!="sslmode"]
                pairs.append(("sslmode","verify-full"))
                if "sslrootcert" not in options:
                    pairs.append(("sslrootcert",os.getenv("PGSSLROOTCERT") or certifi.where()))
                url=urllib.parse.urlunsplit(parsed_db._replace(query=urllib.parse.urlencode(pairs)))
                mode=["verify-full"]
            if mode!=["verify-full"]:raise ValueError("Production database URL must use sslmode=verify-full and a trusted CA.")
        key=os.getenv("NEXUS_ENCRYPTION_KEY","")
        if not key:raise ValueError("NEXUS_ENCRYPTION_KEY is required.")
        return cls(pathlib.Path(os.getenv("NEXUS_DATA_DIR","./hosted-data")).resolve(),url,key,origin,dev,HostedOpenVINOConfig.from_env(),RemoteGPUConfig.from_env())

class Throttle:
    def __init__(self):self.lock=threading.Lock();self.buckets={}
    def accept(self,key,limit,period=60):
        now=time.monotonic()
        with self.lock:
            if len(self.buckets)>10000:self.buckets={k:v for k,v in self.buckets.items() if v and v[-1]>now-600}
            if key not in self.buckets and len(self.buckets)>=10000:return False
            q=self.buckets.setdefault(key,collections.deque())
            while q and q[0]<=now-period:q.popleft()
            if len(q)>=limit:return False
            q.append(now);return True

class Tenants:
    def __init__(self,cfg,accounts):
        self.cfg=cfg;self.accounts=accounts;self.items={};self.lock=threading.Lock();self.slots=InferenceGate(8);self.throttle=Throttle();self.health=RouteHealth();self.openvino=HostedOpenVINO(cfg.openvino) if cfg.openvino else None;self.remote_gpu=RemoteGPU(cfg.remote_gpu) if cfg.remote_gpu else None
    def get(self,session):
        id=session["account_id"]
        with self.lock:
            if id not in self.items:
                root=self.cfg.root/"users"/id
                db=PostgresStore(root,self.cfg.url,"nexus_u_"+id) if self.cfg.url else Store(root)
                existing=db.settings()
                fast={"name":session["username"],"model_path":"","asr_model_path":"","local_ollama":False}
                # First hosted setup only: migration preserves explicit choices.
                if not existing.get("hosted_fast_defaults"):
                    fast["hosted_fast_defaults"]=True
                    if existing.get("cloud_timeout")==180:fast["cloud_timeout"]=45
                    if existing.get("cloud_daily_limit")==60:fast["cloud_daily_limit"]=0
                    if existing.get("parallel_cloud")==1:fast["parallel_cloud"]=4 if session.get("role")=="admin" else 2
                changes={k:v for k,v in fast.items() if existing.get(k)!=v}
                if changes:db.update_settings(changes)
                gateway=HostedGateway(db,self.accounts,id,self.slots,self.throttle,self.health,self.openvino,self.remote_gpu)
                def parallel():
                    ctl=self.accounts.control(id)
                    return 1 if ctl["suspended"] else 4 if ctl["role"]=="admin" else ctl["limits"]["parallel"]
                app=Nexus(root,gateway,store=db,action_gate=lambda kind:self.accounts.charge_action(id,kind),parallel_limit=parallel,immediate_admission=True)
                app.start_scheduler();self.items[id]=app
            return self.items[id]
    def close(self):
        for a in self.items.values():a.scheduler_stop.set();a.queue.close()

def create_app(cfg=None):
    cfg=cfg or Config.from_env()
    @contextlib.asynccontextmanager
    async def lifespan(app):
        lease=InstanceLock(cfg.root)
        try:
            accounts=Accounts(cfg.root,cfg.url,cfg.key);app.state.accounts=accounts;app.state.tenants=Tenants(cfg,accounts);app.state.throttle=Throttle()
            yield
        finally:
            if hasattr(app.state,"tenants"):app.state.tenants.close()
            lease.close()
    app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
    host=urllib.parse.urlsplit(cfg.origin).netloc
    @app.middleware("http")
    async def protect(req,call_next):
        if req.url.path!="/healthz" and req.headers.get("host")!=host:return JSONResponse({"error":"Unrecognized host."},403)
        if req.method not in {"GET","HEAD"} and req.headers.get("origin")!=cfg.origin:return JSONResponse({"error":"Invalid request origin."},403)
        started=time.perf_counter()
        response=await call_next(req)
        if req.url.path=="/api/state":response.headers["Server-Timing"]="workspace;dur=%.2f"%((time.perf_counter()-started)*1000)
        for key,value in {"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer","X-Frame-Options":"DENY","Content-Security-Policy":"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"}.items():response.headers[key]=value
        if not cfg.dev:response.headers["Strict-Transport-Security"]="max-age=31536000"
        return response
    @app.exception_handler(HTTPException)
    async def http_error(req,e):return JSONResponse({"error":e.detail},e.status_code)
    def session(req,write=False,optional=False):
        data=req.app.state.accounts.session(req.cookies.get(COOKIE,""))
        if not data:
            if optional:return None
            raise HTTPException(401,"Login required.")
        if write and not hmac.compare_digest(req.headers.get("X-Nexus-Token",""),data["csrf"]):raise HTTPException(403,"Invalid session token.")
        if not req.app.state.throttle.accept(("http",data["account_id"]),180):raise HTTPException(429,"Too many requests.")
        return data
    def admin_session(req,write=False):
        s=session(req,write)
        if s["role"]!="admin":raise HTTPException(403,"Administrator access required.")
        return s
    async def payload(req,limit=350000):
        if not req.headers.get("content-type","").lower().startswith("application/json"):raise HTTPException(415,"Expected JSON.")
        chunks=[];size=0
        async for part in req.stream():
            size+=len(part)
            if size>limit:raise HTTPException(413,"Request too large.")
            chunks.append(part)
        try:data=json.loads(b"".join(chunks))
        except (ValueError,UnicodeError):raise HTTPException(400,"Invalid JSON.")
        if not isinstance(data,dict):raise HTTPException(400,"Expected a JSON object.")
        return data
    @app.get("/healthz")
    def health(req:Request):
        try:req.app.state.accounts.db.one("SELECT 1 AS ok")
        except Exception:return JSONResponse({"status":"unavailable"},503)
        return {"status":"ok"}
    @app.get("/login")
    def login_page():return FileResponse(WEB/"login.html")
    @app.post("/auth/login")
    async def login(req:Request):
        data=await payload(req,4096);accounts=req.app.state.accounts; throttle=req.app.state.throttle
        name=str(data.get("username",""))[:64].lower();ip=req.client.host if req.client else "unknown"
        if not throttle.accept(("login-ip",ip),15,300) or not throttle.accept(("login-user",name),8,300) or not throttle.accept("login-global",60,60):raise HTTPException(429,"Too many login attempts. Try again later.")
        token=await run_in_threadpool(accounts.login,data.get("username"),data.get("password"))
        if not token:raise HTTPException(401,"Incorrect username or password.")
        response=JSONResponse({"ok":True})
        response.set_cookie(COOKIE,token,httponly=True,secure=not cfg.dev,samesite="strict",max_age=43200,path="/")
        return response
    @app.post("/auth/logout")
    def logout(req:Request):
        session(req,True);req.app.state.accounts.logout(req.cookies.get(COOKIE,""))
        res=JSONResponse({"ok":True});res.delete_cookie(COOKIE,path="/",secure=not cfg.dev,httponly=True,samesite="strict");return res
    @app.get("/")
    def index(req:Request):
        return FileResponse(WEB/"index.html") if session(req,optional=True) else RedirectResponse("/login")
    @app.get("/account")
    def account(req:Request):
        return FileResponse(WEB/"account.html") if session(req,optional=True) else RedirectResponse("/login")
    @app.get("/api/account")
    def account_config(req:Request):
        s=session(req);accounts=req.app.state.accounts
        quota=accounts.summary(s["account_id"])
        if s["role"]!="admin":quota.pop("remote_gpu_attempts",None)
        return {"name":s["username"],"token":s["csrf"],"providers":accounts.public_config(s["account_id"]),"quota":quota}
    @app.post("/api/account")
    async def save_account(req:Request):
        s=await run_in_threadpool(session,req,True);data=await payload(req,8192)
        try:
            if set(data)=={"use_shared"}:await run_in_threadpool(req.app.state.accounts.shared_optin,s["account_id"],data["use_shared"])
            else:await run_in_threadpool(req.app.state.accounts.save_provider,s["account_id"],data.get("provider"),data.get("config"))
        except PermissionError as e:raise HTTPException(403,str(e))
        except ValueError as e:raise HTTPException(400,str(e))
        return {"ok":True}
    @app.post("/api/account/password")
    async def password_change(req:Request):
        s=await run_in_threadpool(session,req,True);data=await payload(req,4096)
        if not req.app.state.throttle.accept(("password",s["account_id"]),5,300):raise HTTPException(429,"Too many password change attempts.")
        try:await run_in_threadpool(req.app.state.accounts.change_password,s["account_id"],data.get("current"),data.get("new"))
        except ValueError as e:raise HTTPException(400,str(e))
        res=JSONResponse({"ok":True});res.delete_cookie(COOKIE,path="/",secure=not cfg.dev,httponly=True,samesite="strict");return res
    @app.get("/admin")
    def admin_page(req:Request):
        s=session(req,optional=True)
        if not s:return RedirectResponse("/login")
        if s["role"]!="admin":raise HTTPException(403,"Administrator access required.")
        return FileResponse(WEB/"admin.html")
    @app.get("/api/admin")
    def admin_data(req:Request):
        s=admin_session(req)
        try:return {**req.app.state.accounts.admin_state(s["account_id"]),"token":s["csrf"],"capacity":req.app.state.tenants.slots.snapshot()}
        except PermissionError as e:raise HTTPException(403,str(e))
    @app.post("/api/admin/{action}")
    async def admin_action(action:str,req:Request):
        s=await run_in_threadpool(admin_session,req,True);data=await payload(req,12000)
        accounts=req.app.state.accounts;actor=s["account_id"]
        try:
            if action=="create":
                if set(data)!={"username","password"}:raise ValueError("Username and password required.")
                await run_in_threadpool(accounts.create,data["username"],data["password"],actor)
            elif action=="user":
                if set(data)!={"id","patch"}:raise ValueError("User and changes required.")
                await run_in_threadpool(accounts.update_user,actor,data["id"],data["patch"])
            elif action=="shared":
                if set(data)!={"provider","config"}:raise ValueError("Provider and configuration required.")
                await run_in_threadpool(accounts.save_shared,actor,data["provider"],data["config"])
            elif action=="policy":
                await run_in_threadpool(accounts.update_policy,actor,data)
            else:raise HTTPException(404,"Unknown admin action.")
        except PermissionError as e:raise HTTPException(403,str(e))
        except (ValueError,TypeError) as e:raise HTTPException(400,str(e))
        return {"ok":True}
    @app.get("/{asset}")
    def static(asset:str):
        if asset not in {"app.js","style.css","mark.svg","hosted.js","hosted.css","admin.js","admin.css"}:raise HTTPException(404,"Not found.")
        return FileResponse(WEB/asset)
    @app.get("/api/{path:path}")
    def get_api(path:str,req:Request):
        s=session(req);a=req.app.state.tenants.get(s);q=dict(req.query_params)
        try:
            if path=="state":
                data=a.state()
                if s["role"]=="admin":data["settings"]["cloud_daily_limit"]=0
                quota=data["inference"]["account_quota"]
                cap=1 if quota["suspended"] else quota["limits"]["parallel"]
                data["settings"]["parallel_cloud"]=min(data["settings"]["parallel_cloud"],cap)
                return {**data,"token":s["csrf"],"hosted":True,"account_role":s["role"]}
            downloads={"export":(a.export,[],"nexus-backup.zip"),"release/package":(a.governance.package,[q.get("id")],"nexus-release.zip"),"run/export":(a.engineering.export,[q.get("id")],"nexus-run.zip"),"project/export":(a.project_export,[q.get("project")],"nexus-project.zip"),"git/bundle":(a.git.bundle,[q.get("project")],"nexus-project.bundle")}
            if path in downloads:
                fn,args,name=downloads[path];return Response(fn(*args),media_type="application/octet-stream",headers={"Content-Disposition":'attachment; filename="'+name+'"'})
            return a.get("/api/"+path,q)
        except KeyError:raise HTTPException(404,"Not found.")
        except (ValueError,OSError) as e:raise HTTPException(400,str(e))
    @app.post("/api/{path:path}")
    async def post_api(path:str,req:Request):
        s=await run_in_threadpool(session,req,True)
        if path in {"run/test","run/verify","voice/transcribe","github/issue","github/checks"}:raise HTTPException(403,"This operation requires an independent trusted execution environment; export and test locally.")
        data=await payload(req,8000000 if path=="project/import" else 350000)
        if path=="settings":
            if data.get("provider") not in {None,"none","hybrid","openvino"} or data.get("local_ollama") or data.get("model_path") or data.get("asr_model_path"):
                raise HTTPException(400,"Hosted mode allows only operator-configured models. Use Account to configure cloud keys.")
            if data.get("provider")=="openvino" and (not cfg.openvino or (s["role"]!="admin" and not cfg.openvino.allow_users)):
                raise HTTPException(400,"Server OpenVINO is not enabled for this account.")
            # Prevent user-provided filesystem locations and device settings from reaching the engine.
            data.update({"model_path":"","asr_model_path":"","device":"CPU","local_ollama":False})
        def work():
            a=req.app.state.tenants.get(s)
            if path=="settings":
                if s["role"]=="admin":data["cloud_daily_limit"]=0
                if type(data.get("parallel_cloud")) is int and data["parallel_cloud"]>a.parallel_limit():data["parallel_cloud"]=a.parallel_limit()
            if path=="project":
                with a.write_lock:
                    if len(a.db.rows("SELECT id FROM projects LIMIT 250"))>=250:raise ValueError("Workspace storage safety cap reached (250 projects). Export existing projects and contact the operator.")
                    return a.post("/api/"+path,data)
            return a.post("/api/"+path,data)
        try:return await run_in_threadpool(work)
        except KeyError:raise HTTPException(404,"Not found.")
        except QuotaError as e:raise HTTPException(429,str(e))
        except PermissionError as e:raise HTTPException(403,str(e))
        except (ValueError,TypeError,OSError) as e:raise HTTPException(400,str(e))
    return app
