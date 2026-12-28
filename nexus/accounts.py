"""Invite-only accounts, RBAC, encrypted provider vaults and transactional quotas."""
import argparse, getpass, hashlib, hmac, json, pathlib, re, secrets, time
from cryptography.fernet import Fernet
from .store import Store, uid, now
from .postgres import PostgresStore
from .providers import utc_day, Provider, ProviderError

PROVIDERS=("groq","nvidia","gemini","openrouter","cerebras")
DEFAULT_LIMITS={"inference":100,"shared":20,"project":5,"chat":50,"meeting":5,"parallel":2}
DEFAULT_POLICY={"shared_enabled":False,"shared_total":200,"max_accounts":32}
class QuotaError(ValueError):pass

def password_hash(password,salt):
    return hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=2**15,r=8,p=1,maxmem=64*1024*1024).hex()

def user_name(raw):
    if not isinstance(raw,str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{3,64}",raw):raise ValueError("Use 3–64 letters, numbers, dots, underscores or hyphens.")
    return raw.lower()

def valid_limits(data,current=None):
    if not isinstance(data,dict) or set(data)-set(DEFAULT_LIMITS):raise ValueError("Unknown quota fields.")
    limits={**(current or DEFAULT_LIMITS),**data}
    for k,v in limits.items():
        if type(v) is not int or not ((1<=v<=4) if k=="parallel" else (0<=v<=100000)):
            raise ValueError("Quota must be 0–100000; parallel must be 1–4.")
    return limits

def provider_config(env,provider,config):
    if provider not in PROVIDERS:raise ValueError("Unsupported hosted provider.")
    if not isinstance(config,dict) or set(config)-{"key","model","enabled","daily_limit","remove"}:raise ValueError("Invalid provider settings.")
    model=config.get("model","");key=config.get("key","");enabled=config.get("enabled",False);limit=config.get("daily_limit",0);remove=config.get("remove",False)
    if not isinstance(key,str) or len(key)>2048 or any(ord(c)<33 or ord(c)>126 for c in key) or not isinstance(model,str) or len(model)>200 or any(ord(c)<32 for c in model):raise ValueError("Invalid API key or model ID.")
    if type(enabled) is not bool or type(remove) is not bool or type(limit) is not int or not 0<=limit<=100000:raise ValueError("Invalid model limits or toggle.")
    prefix=provider.upper()+"_"
    if remove:return {k:v for k,v in env.items() if not k.startswith(prefix)}
    key=key or env.get(prefix+"API_KEY","")
    if enabled and (not key or not model):raise ValueError("Key and model ID required to enable provider.")
    if provider=="openrouter" and enabled and not (model.endswith(":free") or model=="openrouter/free"):raise ValueError("Select an explicitly free OpenRouter model.")
    # Never permit a key itself to become a visible model label.
    if key and key in model:raise ValueError("Model ID cannot include a secret.")
    return {**env,prefix+"API_KEY":key,prefix+"MODEL":model,prefix+"ALLOW":str(enabled).lower(),prefix+"DAILY_LIMIT":str(limit)}

def public_providers(env,shared=False):
    from .providers import redact
    return [{"id":p,"has_key":bool(env.get(p.upper()+"_API_KEY")),"model":redact(env.get(p.upper()+"_MODEL",""),env),"enabled":env.get(p.upper()+"_ALLOW")=="true","daily_limit":int(env.get(p.upper()+"_DAILY_LIMIT","0"))} for p in PROVIDERS]

class Accounts:
    def __init__(self,root,url,key,schema="nexus_auth"):
        self.db=PostgresStore(pathlib.Path(root)/"auth",url,schema,False) if url else Store(pathlib.Path(root)/"auth")
        self.fernet=Fernet(key.encode())
        with self.db.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            c.executescript("""
            CREATE TABLE IF NOT EXISTS accounts(id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL, salt TEXT NOT NULL, password_hash TEXT NOT NULL, credentials TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, account_id TEXT NOT NULL, csrf TEXT NOT NULL, expires BIGINT NOT NULL);
            CREATE INDEX IF NOT EXISTS ix_sessions_expiry ON sessions(expires);
            CREATE TABLE IF NOT EXISTS account_controls(account_id TEXT PRIMARY KEY, role TEXT NOT NULL, suspended INTEGER NOT NULL, limits TEXT NOT NULL, use_shared INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS host_config(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS hosted_usage(day TEXT NOT NULL, account_id TEXT NOT NULL, category TEXT NOT NULL, source TEXT NOT NULL, provider TEXT NOT NULL, n BIGINT NOT NULL, successes BIGINT NOT NULL DEFAULT 0, input_tokens BIGINT NOT NULL DEFAULT 0, output_tokens BIGINT NOT NULL DEFAULT 0, latency_ms BIGINT NOT NULL DEFAULT 0, PRIMARY KEY(day,account_id,category,source,provider));
            CREATE INDEX IF NOT EXISTS ix_hosted_usage_day ON hosted_usage(day,category,source);
            CREATE TABLE IF NOT EXISTS host_audit(id TEXT PRIMARY KEY, created TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL);
            """)
            # Existing accounts retain identities, sessions, encrypted provider keys and workspaces.
            # No existing user is automatically elevated. The shell operator must promote the owner.
            c.execute("INSERT INTO account_controls(account_id,role,suspended,limits,use_shared) SELECT id,'user',0,?,0 FROM accounts WHERE id NOT IN (SELECT account_id FROM account_controls) ON CONFLICT(account_id) DO NOTHING",(json.dumps(DEFAULT_LIMITS),))
            for k,v in {"policy":json.dumps(DEFAULT_POLICY),"shared":self.encrypt({})}.items():
                c.execute("INSERT INTO host_config VALUES(?,?) ON CONFLICT(key) DO NOTHING",(k,v))
    def encrypt(self,value):return self.fernet.encrypt(json.dumps(value).encode()).decode()
    def decrypt(self,value):return json.loads(self.fernet.decrypt(value.encode()))
    def _control(self,c,id):
        row=c.execute("SELECT * FROM account_controls WHERE account_id=?",(id,)).fetchone()
        if not row:raise QuotaError("Account unavailable.")
        return {**dict(row),"limits":json.loads(row["limits"])}
    def control(self,id):
        with self.db.conn() as c:return self._control(c,id)
    def _admin(self,c,id):
        ctl=self._control(c,id)
        if ctl["role"]!="admin" or ctl["suspended"]:raise PermissionError("Administrator access required.")
        return ctl
    def _policy(self,c):return json.loads(c.execute("SELECT value FROM host_config WHERE key='policy'").fetchone()[0])
    def policy(self):
        with self.db.conn() as c:return self._policy(c)
    def _audit(self,c,actor,action,target):
        c.execute("INSERT INTO host_audit VALUES(?,?,?,?,?)",(uid(),now(),actor,action,target))
    def create(self,username,password,actor=None,admin=False):
        username=user_name(username)
        if not isinstance(password,str) or not 12<=len(password)<=256:raise ValueError("Password must have 12–256 characters.")
        salt=secrets.token_hex(16);id=uid();digest=password_hash(password,salt)
        with self.db.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            if actor is not None:
                self._admin(c,actor)
                if admin:raise PermissionError("Administrator promotion is shell-only.")
            if c.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]>=self._policy(c)["max_accounts"]:raise ValueError("Account capacity reached.")
            if c.execute("SELECT id FROM accounts WHERE username=?",(username,)).fetchone():raise ValueError("Username exists.")
            c.execute("INSERT INTO accounts VALUES(?,?,?,?,?)",(id,username,salt,digest,self.encrypt({})))
            c.execute("INSERT INTO account_controls VALUES(?,?,?,?,?)",(id,"admin" if admin else "user",0,json.dumps(DEFAULT_LIMITS),0))
            self._audit(c,actor or "operator","create_admin" if admin else "create_user",id)
        return id
    def promote(self,username):
        # Never called by the public HTTP API. Explicit operator bootstrap/migration.
        with self.db.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT id FROM accounts WHERE username=?",(user_name(username),)).fetchone()
            if not row:raise ValueError("Account not found.")
            id=row["id"]
            c.execute("UPDATE account_controls SET role='admin',suspended=0 WHERE account_id=?",(id,))
            c.execute("DELETE FROM sessions WHERE account_id=?",(id,))
            self._audit(c,"operator","promote_admin",id)
    def login(self,username,password):
        try:username=user_name(username)
        except ValueError:username=""
        if not isinstance(password,str) or len(password)>256:password=""
        row=self.db.one("SELECT id,salt,password_hash FROM accounts WHERE username=?",(username,))
        hashed=password_hash(password,row["salt"] if row else "0"*32)
        if not hmac.compare_digest(hashed,row["password_hash"] if row else "0"*64) or not row:return None
        token=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(32)
        with self.db.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            if self._control(c,row["id"])["suspended"]:return None
            c.execute("DELETE FROM sessions WHERE expires<=?",(int(time.time()),))
            c.execute("DELETE FROM sessions WHERE account_id=?",(row["id"],))
            c.execute("INSERT INTO sessions VALUES(?,?,?,?)",(self.digest(token),row["id"],csrf,int(time.time())+43200))
        return token
    @staticmethod
    def digest(token):return hashlib.sha256(token.encode()).hexdigest()
    def session(self,token):
        if not token or len(token)>100:return None
        return self.db.one("SELECT s.account_id,s.csrf,a.username,u.role FROM sessions s JOIN accounts a ON a.id=s.account_id JOIN account_controls u ON u.account_id=a.id WHERE s.token_hash=? AND s.expires>? AND u.suspended=0",(self.digest(token),int(time.time())))
    def logout(self,token):
        if token and len(token)<=100:self.db.run("DELETE FROM sessions WHERE token_hash=?",(self.digest(token),))
    def revoke(self,username):
        self.db.run("DELETE FROM sessions WHERE account_id IN (SELECT id FROM accounts WHERE username=?)",(user_name(username),))
    def change_password(self,id,current,new):
        if not isinstance(current,str) or len(current)>256 or not isinstance(new,str) or not 12<=len(new)<=256:raise ValueError("New password must contain 12–256 characters.")
        row=self.db.one("SELECT salt,password_hash FROM accounts WHERE id=?",(id,))
        if not row or not hmac.compare_digest(password_hash(current,row["salt"]),row["password_hash"]):raise ValueError("Current password is incorrect.")
        salt=secrets.token_hex(16);digest=password_hash(new,salt)
        with self.db.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            current_row=c.execute("SELECT password_hash FROM accounts WHERE id=?",(id,)).fetchone()
            if self._control(c,id)["suspended"] or not hmac.compare_digest(current_row["password_hash"],row["password_hash"]):raise ValueError("Account changed. Sign in again.")
            c.execute("UPDATE accounts SET salt=?,password_hash=? WHERE id=?",(salt,digest,id))
            c.execute("DELETE FROM sessions WHERE account_id=?",(id,))
            self._audit(c,id,"password_changed",id)
    def credentials(self,id):
        row=self.db.one("SELECT credentials FROM accounts WHERE id=?",(id,))
        if not row:raise ValueError("Account unavailable.")
        return self.decrypt(row["credentials"])
    def shared_credentials(self):
        return self.decrypt(self.db.one("SELECT value FROM host_config WHERE key='shared'")["value"])
    def save_provider(self,id,provider,config):
        with self.db.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            if self._control(c,id)["suspended"]:raise PermissionError("Account suspended.")
            row=c.execute("SELECT credentials FROM accounts WHERE id=?",(id,)).fetchone()
            env=provider_config(self.decrypt(row["credentials"]),provider,config)
            c.execute("UPDATE accounts SET credentials=? WHERE id=?",(self.encrypt(env),id))
    def save_shared(self,actor,provider,config):
        with self.db.conn() as c:
            c.execute("BEGIN IMMEDIATE");self._admin(c,actor)
            row=c.execute("SELECT value FROM host_config WHERE key='shared'").fetchone()
            env=provider_config(self.decrypt(row["value"]),provider,config)
            c.execute("UPDATE host_config SET value=? WHERE key='shared'",(self.encrypt(env),))
            self._audit(c,actor,"update_shared_provider",provider)
    def shared_optin(self,id,value):
        if type(value) is not bool:raise ValueError("Expected a boolean opt-in.")
        with self.db.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            if self._control(c,id)["suspended"]:raise PermissionError("Account suspended.")
            c.execute("UPDATE account_controls SET use_shared=? WHERE account_id=?",(int(value),id))
    def update_user(self,actor,id,patch):
        if not isinstance(patch,dict) or set(patch)-{"limits","suspended"}:raise ValueError("Unknown account changes.")
        with self.db.conn() as c:
            c.execute("BEGIN IMMEDIATE");self._admin(c,actor)
            ctl=self._control(c,id)
            if ctl["role"]=="admin":raise PermissionError("Administrator policy is operator-managed.")
            limits=valid_limits(patch.get("limits",{}),ctl["limits"])
            suspended=patch.get("suspended",bool(ctl["suspended"]))
            if type(suspended) is not bool:raise ValueError("Expected suspension boolean.")
            c.execute("UPDATE account_controls SET limits=?,suspended=? WHERE account_id=?",(json.dumps(limits),int(suspended),id))
            if suspended:c.execute("DELETE FROM sessions WHERE account_id=?",(id,))
            self._audit(c,actor,"update_user",id)
    def update_policy(self,actor,patch):
        if not isinstance(patch,dict) or set(patch)-{"shared_enabled","shared_total"}:raise ValueError("Unknown policy field.")
        with self.db.conn() as c:
            c.execute("BEGIN IMMEDIATE");self._admin(c,actor)
            policy={**self._policy(c),**patch}
            if type(policy["shared_enabled"]) is not bool or type(policy["shared_total"]) is not int or not 0<=policy["shared_total"]<=100000:raise ValueError("Invalid shared pool policy.")
            c.execute("UPDATE host_config SET value=? WHERE key='policy'",(json.dumps(policy),))
            self._audit(c,actor,"update_shared_policy","platform")
    def public_config(self,id):return public_providers(self.credentials(id))
    def _count(self,c,day,id=None,category="inference",source=None,provider=None):
        query="SELECT COALESCE(SUM(n),0) AS total FROM hosted_usage WHERE day=? AND category=?";args=[day,category]
        for col,val in (("account_id",id),("source",source),("provider",provider)):
            if val is not None:query+=" AND "+col+"=?";args.append(val)
        return int(c.execute(query,tuple(args)).fetchone()[0])
    def _increment(self,c,day,id,category,source="",provider=""):
        c.execute("INSERT INTO hosted_usage(day,account_id,category,source,provider,n) VALUES(?,?,?,?,?,1) ON CONFLICT(day,account_id,category,source,provider) DO UPDATE SET n=hosted_usage.n+1",(day,id,category,source,provider))
    def charge_action(self,id,category):
        if category not in {"project","chat","meeting"}:raise ValueError("Unknown operation.")
        day=utc_day()
        with self.db.conn() as c:
            c.execute("BEGIN IMMEDIATE");ctl=self._control(c,id)
            if ctl["suspended"]:raise QuotaError("Account suspended.")
            if ctl["role"]!="admin" and self._count(c,day,id,category)>=ctl["limits"][category]:raise QuotaError("Daily "+category+" quota reached (UTC).")
            self._increment(c,day,id,category)
    def reserve_inference(self,id,source,p,role="",personal_limit=0):
        day=utc_day()
        with self.db.conn() as c:
            c.execute("BEGIN IMMEDIATE");ctl=self._control(c,id);admin=ctl["role"]=="admin"
            if ctl["suspended"]:raise ProviderError("access","Account suspended.")
            if not admin:
                count=self._count(c,day,id)
                if count>=ctl["limits"]["inference"] or (personal_limit and count>=personal_limit):raise ProviderError("account_budget","Account daily AI attempt quota reached (UTC).")
            # The shared ledger separates regular traffic from administrator traffic.
            ledger_source=("admin-shared" if admin else "shared") if source=="shared" else "own"
            if source=="shared":
                policy=self._policy(c)
                if not policy["shared_enabled"] or not ctl["use_shared"]:raise ProviderError("shared_budget","Shared inference is not enabled or opted in.")
                if not admin and (self._count(c,day,id,source="shared")>=ctl["limits"]["shared"] or self._count(c,day,source="shared")>=policy["shared_total"]):
                    raise ProviderError("shared_budget","Shared allowance exhausted; connect your own key.")
                env=self.decrypt(c.execute("SELECT value FROM host_config WHERE key='shared'").fetchone()[0])
            else:
                env=self.decrypt(c.execute("SELECT credentials FROM accounts WHERE id=?",(id,)).fetchone()[0])
            live=Provider.load(p.name,env,role)
            if not live.enabled or live.model!=p.model or not hmac.compare_digest(live.key,p.key):raise ProviderError("config","Provider configuration changed; retry.")
            # A personal key's optional cap is by user/provider; administrator shared usage
            # bypasses the regular shared pool and its regular-provider caps.
            if live.daily_limit and not (admin and source=="shared"):
                count=self._count(c,day,None if source=="shared" else id,source=ledger_source,provider=p.name)
                if count>=live.daily_limit:raise ProviderError("shared_budget" if source=="shared" else "budget","Provider application allowance reached.")
            self._increment(c,day,id,"inference",ledger_source,p.name)
            return (day,id,ledger_source,p.name)
    def reserve_remote_inference(self,id,allow_users,daily_limit,personal_limit=0):
        """Charge any remote GPU attempt against the global operator cap.
        Regular users also need the shared pool opt-in and live account quotas.
        The same schema transaction lock serializes reservations across users.
        """
        if type(daily_limit) is not int or daily_limit<1:raise ProviderError("config","Invalid remote GPU attempt cap.")
        day=utc_day()
        with self.db.conn() as c:
            c.execute("BEGIN IMMEDIATE");ctl=self._control(c,id);admin=ctl["role"]=="admin"
            if ctl["suspended"]:raise ProviderError("access","Account suspended.")
            if not admin:
                if not allow_users:raise ProviderError("access","Remote GPU is not enabled for this account.")
                count=self._count(c,day,id)
                if count>=ctl["limits"]["inference"] or (personal_limit and count>=personal_limit):
                    raise ProviderError("account_budget","Account daily AI attempt quota reached (UTC).")
                policy=self._policy(c)
                if not policy["shared_enabled"] or not ctl["use_shared"]:
                    raise ProviderError("shared_budget","Shared inference is not enabled or opted in.")
                if self._count(c,day,id,source="shared")>=ctl["limits"]["shared"] or self._count(c,day,source="shared")>=policy["shared_total"]:
                    raise ProviderError("shared_budget","Shared allowance exhausted.")
            if self._count(c,day,provider="remote")>=daily_limit:
                raise ProviderError("budget","Remote GPU daily operator attempt cap reached (UTC).")
            source="admin-shared" if admin else "shared"
            self._increment(c,day,id,"inference",source,"remote")
            return (day,id,source,"remote")
    def reserve_local_inference(self,id,allow_users=False,personal_limit=0):
        """Atomically charge the same daily AI quota for server-side inference."""
        day=utc_day()
        with self.db.conn() as c:
            c.execute("BEGIN IMMEDIATE");ctl=self._control(c,id);admin=ctl["role"]=="admin"
            if ctl["suspended"] or (not admin and not allow_users):
                raise ProviderError("access","Server OpenVINO is not enabled for this account.")
            if not admin:
                count=self._count(c,day,id)
                if count>=ctl["limits"]["inference"] or (personal_limit and count>=personal_limit):
                    raise ProviderError("account_budget","Account daily AI attempt quota reached (UTC).")
            self._increment(c,day,id,"inference","local","openvino")
            return (day,id,"local","openvino")
    def finish_inference(self,ticket,status,latency,usage):
        day,id,source,provider=ticket;usage=usage or {}
        def num(k):
            v=usage.get(k)
            return v if type(v) is int and 0<=v<=100000000 else 0
        self.db.run("UPDATE hosted_usage SET successes=successes+?,input_tokens=input_tokens+?,output_tokens=output_tokens+?,latency_ms=latency_ms+? WHERE day=? AND account_id=? AND category='inference' AND source=? AND provider=?",(int(status=="success"),num("prompt_tokens"),num("completion_tokens"),int(max(0,latency)*1000),day,id,source,provider))
    def _summary(self,c,id):
        day=utc_day()
        # One bound, read-only aggregate replaces nine sequential auth queries.
        # Admission and spending still use the existing locked, live quota checks.
        row=c.execute("""
            SELECT u.role,u.suspended,u.limits,u.use_shared,
                (SELECT value FROM host_config WHERE key='policy') AS policy_json,
                (SELECT COALESCE(SUM(n),0) FROM hosted_usage
                 WHERE day=? AND category='inference' AND source='shared') AS pool_used,
                (SELECT COALESCE(SUM(n),0) FROM hosted_usage
                 WHERE day=? AND category='inference' AND provider='remote') AS remote_used,
                COALESCE(SUM(CASE WHEN h.category='inference' THEN h.n ELSE 0 END),0) AS inference,
                COALESCE(SUM(CASE WHEN h.category='project' THEN h.n ELSE 0 END),0) AS project,
                COALESCE(SUM(CASE WHEN h.category='chat' THEN h.n ELSE 0 END),0) AS chat,
                COALESCE(SUM(CASE WHEN h.category='meeting' THEN h.n ELSE 0 END),0) AS meeting,
                COALESCE(SUM(CASE WHEN h.category='inference' AND
                  h.source=CASE WHEN u.role='admin' THEN 'admin-shared' ELSE 'shared' END
                  THEN h.n ELSE 0 END),0) AS shared,
                COALESCE(SUM(h.successes),0) AS successes,
                COALESCE(SUM(h.input_tokens),0) AS input_tokens,
                COALESCE(SUM(h.output_tokens),0) AS output_tokens
            FROM account_controls u
            LEFT JOIN hosted_usage h ON h.account_id=u.account_id AND h.day=?
            WHERE u.account_id=?
            GROUP BY u.account_id,u.role,u.suspended,u.limits,u.use_shared
        """,(day,day,day,id)).fetchone()
        if not row:raise QuotaError("Account unavailable.")
        row=dict(row);admin=row["role"]=="admin";policy=json.loads(row["policy_json"])
        limits={k:(4 if k=="parallel" else None) if admin else v for k,v in json.loads(row["limits"]).items()}
        used={k:int(row[k]) for k in ("inference","project","chat","meeting","shared","successes","input_tokens","output_tokens")}
        return {"day":day,"role":row["role"],"suspended":bool(row["suspended"]),"limits":limits,"used":used,
                "use_shared":bool(row["use_shared"]),"shared_enabled":policy["shared_enabled"],
                "shared_pool_remaining":max(0,policy["shared_total"]-int(row["pool_used"])),
                "remote_gpu_attempts":int(row["remote_used"])}
    def summary(self,id):
        with self.db.conn() as c:return self._summary(c,id)
    def report_context(self,id):
        # Keep encrypted credentials in the auth schema; decrypt only in memory.
        # Do not return this internal context directly to the browser.
        with self.db.conn() as c:
            summary=self._summary(c,id)
            row=c.execute("SELECT credentials AS own,(SELECT value FROM host_config WHERE key='shared') AS shared FROM accounts WHERE id=?",(id,)).fetchone()
            if not row:raise ValueError("Account unavailable.")
            return summary,{"own":self.decrypt(row["own"]),"shared":self.decrypt(row["shared"])}
    def admin_state(self,actor):
        with self.db.conn() as c:
            self._admin(c,actor);policy=self._policy(c);day=utc_day()
            rows=list(c.execute("SELECT id,username FROM accounts ORDER BY username"))
            users=[{**dict(r),**self._summary(c,r["id"])} for r in rows]
            shared=public_providers(self.decrypt(c.execute("SELECT value FROM host_config WHERE key='shared'").fetchone()[0]))
            usage=[{k:(int(v) if k in {"n","successes","input_tokens","output_tokens","latency_ms"} else v) for k,v in dict(r).items()} for r in c.execute("SELECT source,provider,SUM(n) AS n,SUM(successes) AS successes,SUM(input_tokens) AS input_tokens,SUM(output_tokens) AS output_tokens,SUM(latency_ms) AS latency_ms FROM hosted_usage WHERE day=? AND category='inference' GROUP BY source,provider",(day,))]
            audit=[dict(r) for r in c.execute("SELECT created,actor,action,target FROM host_audit ORDER BY created DESC,rowid DESC LIMIT 30")]
            month=c.execute("SELECT COALESCE(SUM(n),0) AS attempts,COALESCE(SUM(input_tokens),0) AS input_tokens,COALESCE(SUM(output_tokens),0) AS output_tokens FROM hosted_usage WHERE day>=? AND day<=? AND category='inference'",(day[:7]+"-01",day)).fetchone()
            return {"day":day,"month":{k:int(v) for k,v in dict(month).items()},"policy":policy,"users":users,"providers":shared,"usage":usage,"shared_used":self._count(c,day,source="shared"),"audit":audit}

def main():
    parser=argparse.ArgumentParser();parser.add_argument("action",choices=["create","create-admin","promote","revoke"]);parser.add_argument("username");args=parser.parse_args()
    from server import Config
    cfg=Config.from_env();accounts=Accounts(cfg.root,cfg.url,cfg.key)
    if args.action in {"create","create-admin"}:
        password=getpass.getpass("Password (12+ characters): ")
        if password!=getpass.getpass("Confirm password: "):raise SystemExit("Passwords differ.")
        accounts.create(args.username,password,admin=args.action=="create-admin");print("Account created.")
    elif args.action=="promote":accounts.promote(args.username);print("Administrator enabled; sign in again.")
    else:accounts.revoke(args.username);print("Sessions revoked.")
if __name__=="__main__":main()
