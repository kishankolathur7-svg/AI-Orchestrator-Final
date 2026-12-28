"""Shared/BYOK routing with bounded fan-out, health ranking and central admission."""
import collections, hashlib, math, threading, time
from dataclasses import replace
from .models import Gateway,ModelError,bounded
from .providers import Provider,ProviderError,complete,redact,ORDER,LABELS,daily_budget,combined_budget,exhausted,CODING,REVIEW,utc_day,TRANSIENT
from .accounts import PROVIDERS

class InferenceGate:
    """One process-wide cap, account caps, bounded waiting, gentle admin priority."""
    def __init__(self,capacity=8):
        self.capacity=capacity;self.cv=threading.Condition();self.active=collections.Counter();self.waiters=[];self.admin_streak=0
    def acquire(self,id,cap,admin=False,wait=30):
        ticket=(object(),id,cap,admin);end=time.monotonic()+wait
        with self.cv:
            if len(self.waiters)>=64:return False
            self.waiters.append(ticket)
            try:
                while True:
                    ready=[t for t in self.waiters if self.active[t[1]]<t[2]]
                    owners=[t for t in ready if t[3]];users=[t for t in ready if not t[3]]
                    first=(owners[0] if owners and (self.admin_streak<2 or not users) else users[0] if users else None)
                    if first is ticket and sum(self.active.values())<self.capacity:
                        self.active[id]+=1;self.admin_streak=self.admin_streak+1 if admin else 0
                        return True
                    left=end-time.monotonic()
                    if left<=0:return False
                    self.cv.wait(min(left,.5))
            finally:
                self.waiters.remove(ticket);self.cv.notify_all()
    def release(self,id):
        with self.cv:
            self.active[id]-=1
            if self.active[id]<=0:self.active.pop(id,None)
            self.cv.notify_all()
    def snapshot(self):
        with self.cv:return {"active":sum(self.active.values()),"waiting":len(self.waiters),"capacity":self.capacity}

class RouteHealth:
    """Non-secret runtime health evidence. Shared credentials share a circuit."""
    def __init__(self):self.lock=threading.Lock();self.data={}
    def key(self,source,p):
        return (source,p.name,p.model,hashlib.sha256(p.key.encode()).hexdigest())
    def state(self,key):
        with self.lock:return dict(self.data.get(key,{}))
    def rank(self,source,p,priority):
        h=self.state(self.key(source,p));now=time.monotonic()
        if h.get("until",0)>now:return (2,priority)
        if now-h.get("recent",0)>900:return (1,priority)
        if h.get("ok"):return (0,h.get("ms",0)+priority*800)
        return (1,priority+10)
    def record(self,source,p,error=None,latency=0):
        key=self.key(source,p);now=time.monotonic()
        with self.lock:
            if len(self.data)>4096:self.data={k:v for k,v in self.data.items() if v.get("recent",0)>now-900 or v.get("until",0)>now}
            h=self.data.get(key,{})
            if error:
                if error.code in {"budget","account_budget","shared_budget","access","consent","config","filtered","truncated","deadline","busy","context"}:return
                delay=max(error.cooldown,15 if error.code in TRANSIENT else 0)
                self.data[key]={**h,"ok":False,"recent":now,"until":now+delay,"code":error.code}
            else:self.data[key]={"ok":True,"recent":now,"until":0,"ms":int(latency*1000) if not h.get("ok") else int(.6*h.get("ms",0)+.4*latency*1000)}

class HostedGateway(Gateway):
    def __init__(self,store,accounts,id,gate,throttle,health,server_openvino=None,remote_gpu=None):
        super().__init__(store);self.accounts=accounts;self.id=id;self.gate=gate;self.throttle=throttle;self.health=health;self.server_openvino=server_openvino;self.remote_gpu=remote_gpu
    def env(self):return self.accounts.credentials(self.id)
    def clean(self,text,vaults):
        for env in vaults.values():text=redact(text,env)
        if self.remote_gpu:text=self.remote_gpu.redact(text)
        return text
    def routes(self,cfg,vaults,summary):
        role=cfg.get("role","");admin=summary["role"]=="admin"
        order=[x.strip() for x in cfg.get("provider_order",",".join(ORDER)).split(",") if x.strip() in PROVIDERS]
        probe=cfg.get("probe_provider")
        if probe:order=[probe] if probe in PROVIDERS else []
        sources=["own","shared"] if admin else ["shared","own"]
        result=[]
        for source in sources:
            if source=="shared" and (not summary["use_shared"] or not summary["shared_enabled"] or (not admin and (summary["used"]["shared"]>=summary["limits"]["shared"] or summary["shared_pool_remaining"]<=0))):continue
            candidates=[Provider.load(name,vaults[source],role) for name in dict.fromkeys(order)]
            candidates=[p for p in candidates if p.enabled]
            candidates.sort(key=lambda p:self.health.rank(source,p,order.index(p.name)))
            result.extend((source,p) for p in candidates)
        # Give the preferred funding source the first opportunities, then try the
        # other one before burning the entire operation deadline on slow routes.
        primary=[r for r in result if r[0]==sources[0]]
        secondary=[r for r in result if r[0]==sources[1]]
        ranked=primary[:2]+secondary[:2]+primary[2:]+secondary[2:]
        remote=self.remote_gpu
        full=self._order(cfg)
        if remote and remote.access(summary) and "remote" in full and (not probe or probe=="remote"):
            position=full.index("remote")
            prior=[r for r in ranked if full.index(r[1].name)<position]
            after=[r for r in ranked if full.index(r[1].name)>position]
            return prior+[("remote",remote.provider)]+after
        return ranked
    def report(self,cfg):
        summary,vaults=self.accounts.report_context(self.id)
        routes=self.routes(cfg,vaults,summary);counts,recent=self.usage.report_snapshot();admin=summary["role"]=="admin"
        requested=daily_budget(cfg.get("cloud_daily_limit"),0)
        limit=0 if admin else combined_budget(requested,summary["limits"]["inference"])
        if not admin and summary["limits"]["inference"]==0:limit=0
        budget_block=not admin and (summary["used"]["inference"]>=summary["limits"]["inference"] or exhausted(summary["used"]["inference"],requested))
        result=[]
        for name in PROVIDERS:
            candidates=[(s,p) for s,p in routes if p.name==name]
            source,p=candidates[0] if candidates else ("own",Provider.load(name,vaults["own"]))
            evidence=next((r for r in recent if r["provider"]==name and r["model"]==p.model),None)
            h=self.health.state(self.health.key(source,p));cool=max(0,math.ceil(h.get("until",0)-time.monotonic()))
            state="disabled" if not candidates else "budget exhausted" if budget_block else "cooldown" if cool and all(self.health.state(self.health.key(s,q)).get("until",0)>time.monotonic() for s,q in candidates) else "last success" if evidence and evidence["status"]=="success" else "configured"
            reason=("No enabled personal key or available shared route." if not candidates else ("Account quota exhausted." if budget_block else ("Provider cooling down." if state=="cooldown" else ("Shared allowance" if source=="shared" else "Your API key"))))
            result.append({"id":name,"label":LABELS[name],"model":self.clean(p.model,vaults),"configured":bool(candidates),"status":state,"reason":reason,"calls":counts.get(name,0),"limit":p.daily_limit if source=="own" else 0,"last":evidence,"cooldown_seconds":cool if state=="cooldown" else 0,"max_output_tokens":p.max_output_tokens,"source":source if candidates else None,"sources":[s for s,q in candidates]})
        remote=self.remote_gpu
        if remote:
            p=remote.provider
            access=remote.access(summary)
            selected="remote" in self._order(cfg)
            allowed=access and selected
            used=summary["remote_gpu_attempts"]
            cap=remote.config.daily_limit
            exhausted_gpu=used>=cap
            exhausted_shared=remote.shared_exhausted(summary)
            h=self.health.state(self.health.key("remote",p))
            cool=max(0,math.ceil(h.get("until",0)-time.monotonic()))
            evidence=next((r for r in recent if r["provider"]=="remote" and r["model"]==p.model),None)
            status="disabled" if not allowed else "budget exhausted" if exhausted_gpu or exhausted_shared or budget_block else "cooldown" if cool else "last success" if evidence and evidence["status"]=="success" else "configured"
            reason=("Operator-managed GPU not available to this account." if not access else
                    "Add remote to Hybrid provider priority." if not selected else
                    "Remote GPU global attempt cap exhausted (UTC)." if exhausted_gpu else
                    "Shared allowance exhausted." if exhausted_shared else "Account quota exhausted." if budget_block else
                    "Remote GPU cooling down." if cool else "Operator-managed HTTPS GPU endpoint; test before use.")
            result.append({"id":"remote","label":"Cloud GPU (server)","model":self.clean(p.model,vaults) if access else "",
                           "configured":allowed,"status":status,"reason":reason,"calls":counts.get("remote",0),"limit":0,
                           "pool_used":used if admin else None,"pool_limit":cap if admin else None,
                           "last":evidence,"max_output_tokens":p.max_output_tokens,"source":"remote","sources":["remote"] if allowed else [],
                           "cooldown_seconds":cool if status=="cooldown" else 0})
        else:
            result.append({"id":"remote","label":"Cloud GPU (server)","model":"","configured":False,"status":"disabled",
                           "reason":"Server operator has not configured an HTTPS GPU endpoint.",
                           "calls":counts.get("remote",0),"limit":0,"last":None,"source":"remote","sources":[],
                           "cooldown_seconds":0})
        ov=self.server_openvino
        if ov:
            available=ov.available(summary)
            selected=cfg.get("provider")=="openvino" or (cfg.get("provider")=="hybrid" and "openvino" in self._order(cfg))
            model="Server OpenVINO · "+ov.config.device
            evidence=next((r for r in recent if r["provider"]=="openvino"),None)
            state="disabled" if not available else "budget exhausted" if budget_block else "last success" if evidence and evidence["status"]=="success" else "configured"
            result.append({"id":"openvino","label":"OpenVINO (server)","model":model,"configured":available,
                           "status":state,"reason":("Operator-managed local model; no API key required." if selected else "Select OpenVINO in Settings or add openvino to Hybrid priority.") if available else "Operator has not enabled local inference for this account.",
                           "calls":counts.get("openvino",0),"limit":0,"last":evidence,"max_output_tokens":ov.config.max_tokens,"source":"local",
                           "cooldown_seconds":0,"sources":["local"] if available else []})
        public_summary=dict(summary)
        if not admin:public_summary.pop("remote_gpu_attempts",None)
        return {"providers":result,"today":utc_day(),"used":summary["used"]["inference"],"limit":limit,"consent":cfg.get("cloud_consent",False),"recent":recent,"last_route":self._latest_route,"account_quota":public_summary,"budget_blocked":budget_block}
    def _call(self,source,p,cfg,messages,vaults,limit,timeout,admin):
        live=self.store.settings()
        if cfg.get("cloud_consent") is not True or live.get("cloud_consent") is not True or live.get("provider")!="hybrid":raise ProviderError("consent","Cloud consent revoked.")
        remote=self.remote_gpu if source=="remote" else None
        if source=="remote" and (not remote or p!=remote.provider or "remote" not in self._order(live)):
            raise ProviderError("config","Remote GPU is not enabled.")
        if remote and not remote.slot.acquire(blocking=False):
            raise ProviderError("busy","Remote GPU capacity busy; trying another eligible route.")
        # Reserve centrally before any provider call, including fallbacks. Local evidence
        # is recorded only for admitted requests; the central ledger is authoritative.
        local_limit=0 if admin else combined_budget(daily_budget(cfg.get("cloud_daily_limit"),0),daily_budget(live.get("cloud_daily_limit"),0))
        ticket=None;attempt_id=None;usage={};status="error";start=time.monotonic()
        try:
            clean=[{"role":m["role"],"content":self.clean(m["content"],vaults)} for m in messages]
            if remote and sum(len(m["content"]) for m in clean)>remote.config.max_input_chars:
                raise ProviderError("context","Remote GPU context exceeds the operator's input limit.")
            if not self.throttle.accept(("inference",self.id),60 if admin else 30):
                raise ProviderError("rate_limit","Account inference rate limit reached; retry after a minute.",10)
            ticket=self.accounts.reserve_remote_inference(self.id,remote.config.allow_users,remote.config.daily_limit,local_limit) if remote else self.accounts.reserve_inference(self.id,source,p,cfg.get("role",""),local_limit)
            attempt_id=self.usage.reserve(replace(p,daily_limit=0),cfg.get("role",""),cfg.get("run_id",""),0)
            fresh=self.store.settings()
            if fresh.get("cloud_consent") is not True or fresh.get("provider")!="hybrid":raise ProviderError("consent","Cloud consent revoked before transmission.")
            if remote and "remote" not in self._order(fresh):raise ProviderError("config","Remote GPU route was disabled before transmission.")
            limit=min(limit,self._cloud_cap(p,cfg,fresh))
            if remote and cfg.get("role")=="connection_test":limit=min(limit,128)
            answer,usage=complete(p,clean,limit,self.opener,timeout=timeout)
            status="success"
            self.health.record(source,p,latency=time.monotonic()-start)
            self.last_route={"provider":p.name,"model":self.clean(p.model,vaults),"role":cfg.get("role",""),"source":source}
            return self.clean(answer,vaults)
        except ProviderError as e:
            status=e.code
            # Only a transmitted attempt should influence shared provider health.
            if ticket:self.health.record(source,p,e)
            raise
        except Exception:
            raise ProviderError("error","Unexpected provider or accounting failure.") from None
        finally:
            elapsed=time.monotonic()-start
            if attempt_id is not None:
                try:self.usage.finish(attempt_id,status,elapsed,usage,detail=source+" · "+status)
                except Exception:pass
            if ticket:
                # Quota reservations survive accounting telemetry write failures.
                try:self.accounts.finish_inference(ticket,status,elapsed,usage)
                except Exception:pass
            if remote:remote.slot.release()
    @staticmethod
    def _order(cfg):
        return [x.strip() for x in cfg.get("provider_order",",".join(ORDER)).split(",")]
    def _local_call(self,cfg,messages):
        ov=self.server_openvino
        if not ov:raise ModelError("Server OpenVINO is not configured.","config")
        summary,vaults=self.accounts.report_context(self.id);admin=summary["role"]=="admin"
        if not ov.available(summary):raise ModelError("Server OpenVINO is not enabled for this account.","access")
        live=self.store.settings()
        if live.get("provider") not in {"openvino","hybrid"} or (live.get("provider")=="hybrid" and "openvino" not in self._order(live)):
            raise ModelError("Local route is no longer enabled.","config")
        # Do not acquire or charge an inference slot if the physical device is busy.
        if not ov.slot.acquire(blocking=False):raise ModelError("Server OpenVINO is busy. Retry when the active generation finishes.","busy")
        admitted=False;ticket=None;attempt_id=None;status="error";start=time.monotonic()
        p=Provider("openvino","","","Server OpenVINO · "+ov.config.device,True,0,"",ov.config.max_tokens)
        try:
            cap=min(summary["limits"]["parallel"],max(1,int(cfg.get("parallel_cloud",1))),4)
            admitted=self.gate.acquire(self.id,cap,admin,0)
            if not admitted:raise ModelError("Inference capacity busy.","busy")
            if not self.throttle.accept(("inference",self.id),60 if admin else 30):
                raise ModelError("Account inference rate limit reached; retry after a minute.","rate_limit")
            clean=[{"role":m["role"],"content":self.clean(m["content"],vaults)} for m in messages]
            if sum(len(m["content"]) for m in clean)>ov.config.max_input_chars:
                raise ModelError("Local input exceeds the operator's context size limit. Select less project context.","context")
            limit=min(ov.config.max_tokens,bounded(cfg.get("max_tokens"),768,128,2048),
                      bounded(live.get("max_tokens"),768,128,2048))
            if cfg.get("role")=="connection_test":limit=min(limit,128)
            personal=0 if admin else combined_budget(daily_budget(cfg.get("cloud_daily_limit"),0),daily_budget(live.get("cloud_daily_limit"),0))
            ticket=self.accounts.reserve_local_inference(self.id,ov.config.allow_users,personal)
            attempt_id=self.usage.reserve(p,cfg.get("role",""),cfg.get("run_id",""),0)
            answer=ov.generate(clean,limit)
            status="success";self.last_route={"provider":"openvino","model":p.model,"role":cfg.get("role",""),"source":"local"}
            return self.clean(answer,vaults)
        except ProviderError as e:
            status=e.code;raise ModelError(str(e),"budget" if e.code=="account_budget" else e.code) from None
        except ModelError as e:
            status=e.code;raise
        finally:
            try:
                elapsed=time.monotonic()-start
                if attempt_id is not None:
                    try:self.usage.finish(attempt_id,status,elapsed,detail="local · "+status)
                    except Exception:pass
                if ticket:
                    try:self.accounts.finish_inference(ticket,status,elapsed,{})
                    except Exception:pass
            finally:
                if admitted:self.gate.release(self.id)
                ov.slot.release()
    def generate(self,cfg,messages):
        self.last_route=None
        mode=cfg.get("provider");probe=cfg.get("probe_provider");order=self._order(cfg)
        if mode=="openvino" or probe=="openvino":
            if probe and probe!="openvino":raise ModelError("Choose a valid provider.","config")
            if mode not in {"openvino","hybrid"}:raise ModelError("Enable OpenVINO or Hybrid.","config")
            return self._local_call(cfg,messages)
        local_allowed=bool(self.server_openvino and mode=="hybrid" and not probe and "openvino" in order)
        if local_allowed:
            summary=self.accounts.summary(self.id)
            local_allowed=self.server_openvino.available(summary)
        if local_allowed and not cfg.get("cloud_consent"):
            return self._local_call(cfg,messages)
        retryable={"busy","unavailable","config","truncated","context","provider_budget"}
        # Only an explicitly first-priority local route is tried before cloud.
        local_first=local_allowed and order and order[0]=="openvino"
        if local_first:
            try:return self._local_call(cfg,messages)
            except ModelError as e:
                if e.code not in retryable:raise
        try:return self._generate_cloud(cfg,messages)
        except ModelError as e:
            if not local_first and local_allowed and e.code in retryable:
                return self._local_call(cfg,messages)
            raise
    def _generate_cloud(self,cfg,messages):
        self.last_route=None
        if cfg.get("provider")!="hybrid" or cfg.get("cloud_consent") is not True:raise ModelError("Enable Hybrid and cloud consent.","config")
        summary=self.accounts.summary(self.id);admin=summary["role"]=="admin"
        if summary["suspended"]:raise ModelError("Account suspended.","access")
        if not admin and (summary["used"]["inference"]>=summary["limits"]["inference"] or exhausted(summary["used"]["inference"],daily_budget(cfg.get("cloud_daily_limit"),0))):raise ModelError("Account daily AI quota reached (UTC).","budget")
        direct=cfg.get("role")=="connection_test" and cfg.get("probe_provider") in (*PROVIDERS,"remote")
        cap=min(summary["limits"]["parallel"],max(1,int(cfg.get("parallel_cloud") or 1)),4)
        if not self.gate.acquire(self.id,cap,admin,0 if direct else 5):raise ModelError("Inference capacity busy. Retry or resume shortly.","busy")
        try:
            vaults={"own":self.env(),"shared":self.accounts.shared_credentials()}
            routes=self.routes(cfg,vaults,summary)
            if not routes:raise ModelError("No eligible AI route. Configure your own key or opt in to available shared providers.","config")
            live=self.store.settings();timeout=min(bounded(cfg.get("cloud_timeout"),45,30,300),bounded(live.get("cloud_timeout"),45,30,300))
            deadline=time.monotonic()+(20 if direct else min(120,max(45,timeout*2)))
            retries=0 if direct or cfg.get("role")=="evaluation" else min(bounded(cfg.get("cloud_retries"),1,0,2),bounded(live.get("cloud_retries"),1,0,2),1)
            errors=[];codes=[];attempts=0;pending=[];role=cfg.get("role","")
            for source,p in routes:
                if attempts>=5 or time.monotonic()>=deadline:break
                h=self.health.state(self.health.key(source,p))
                if h.get("until",0)>time.monotonic():errors.append(LABELS[p.name]+" cooling down");continue
                maxout=self._cloud_cap(p,cfg,live)
                preferred=maxout if direct or role=="evaluation" or retries==0 else maxout if cfg.get("run_id") and role in CODING else 4096 if role in CODING or role=="qa" else 2048
                limit=min(maxout,bounded(cfg.get("cloud_output_override"),preferred,128,16384))
                left=max(1,math.ceil(deadline-time.monotonic()))
                # Historical latency can shorten successful routes' timeout without inflating all routes.
                per_call=min(timeout,left,20 if direct else max(30,math.ceil(h.get("ms",15000)/1000*2+15)))
                try:
                    attempts+=1;return self._call(source,p,cfg,messages,vaults,limit,per_call,admin)
                except ProviderError as e:
                    codes.append(e.code);errors.append(LABELS[p.name]+" ("+source+"): "+str(e))
                    if e.code in {"shared_budget","budget","config","busy","context"}:attempts-=1
                    if e.code in {"filtered","consent","access","account_budget"}:raise ModelError(str(e),"budget" if e.code=="account_budget" else e.code) from None
                    if e.code=="truncated" and retries and limit<maxout and attempts<5 and deadline-time.monotonic()>1:
                        try:
                            attempts+=1;return self._call(source,p,cfg,messages,vaults,maxout,min(timeout,max(1,math.ceil(deadline-time.monotonic()))),admin)
                        except ProviderError as retry:
                            codes.append(retry.code);errors.append(LABELS[p.name]+": "+str(retry))
                            if retry.code in {"filtered","consent","access","account_budget"}:raise ModelError(str(retry),"budget" if retry.code=="account_budget" else retry.code) from None
                    elif e.code in {"empty","upstream"} and retries:pending.append((source,p,limit))
            # Never wait through a long provider cooldown. Fall back before a bounded retry.
            for source,p,limit in pending[:1]:
                if attempts>=5 or deadline-time.monotonic()<=2:break
                wait=max(0,self.health.state(self.health.key(source,p)).get("until",0)-time.monotonic())
                if wait>2:continue
                if wait:time.sleep(wait)
                try:return self._call(source,p,cfg,messages,vaults,limit,min(timeout,max(1,math.ceil(deadline-time.monotonic()))),admin)
                except ProviderError as e:
                    codes.append(e.code);errors.append(LABELS[p.name]+": "+str(e))
                    if e.code in {"filtered","consent","access","account_budget"}:raise ModelError(str(e),"budget" if e.code=="account_budget" else e.code) from None
            raise ModelError("No route completed. "+"; ".join(errors[:6]),"truncated" if "truncated" in codes else "provider_budget" if codes and all(c in {"budget","shared_budget"} for c in codes) else "unavailable")
        finally:self.gate.release(self.id)
