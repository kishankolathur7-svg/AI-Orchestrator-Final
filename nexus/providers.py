"""Explicitly enabled, budgeted OpenAI-compatible inference. No SDK needed."""
import datetime, json, os, pathlib, re, socket, time, urllib.error, urllib.parse, urllib.request
from email.utils import parsedate_to_datetime
from dataclasses import dataclass,field

# Endpoints are fixed; only the administrator may configure the optional remote server.
ENDPOINTS = {
    "nvidia": "https://integrate.api.nvidia.com/v1/chat/completions",
    "groq": "https://api.groq.com/openai/v1/chat/completions",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    "cerebras": "https://api.cerebras.ai/v1/chat/completions",
    "remote": "",
}
LABELS={"nvidia":"NVIDIA NIM","groq":"Groq","gemini":"Google Gemini","openrouter":"OpenRouter","cerebras":"Cerebras","remote":"Remote GPU","ollama":"Ollama","openvino":"OpenVINO"}
ORDER=("groq","nvidia","gemini","openrouter","cerebras","remote","openvino","ollama")
CODING={"frontend","backend","ai","devops","designer"}
REVIEW={"qa","security","architect","reviewer"}
CLOUD_TOKEN_MAX=16384
CLOUD_TOKEN_DEFAULT=8192
TRANSIENT={"timeout","network","upstream","empty"}

class ProviderError(RuntimeError):
    def __init__(self,code,message,cooldown=0):
        self.code=code;self.cooldown=cooldown
        super().__init__(message)

def read_env(path):
    """Minimal dotenv: assignment only; no execution, interpolation or logging."""
    values={}
    path=pathlib.Path(path)
    if path.is_file():
        if path.stat().st_size>128_000:raise ProviderError("config","The local .env file is too large.")
        try:
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                line=line.strip()
                if not line or line.startswith("#"):continue
                key,sep,value=line.partition("=")
                key=key.strip()
                if not sep or not re.fullmatch(r"[A-Z][A-Z0-9_]*",key):continue
                value=value.strip()
                if len(value)>=2 and value[0]==value[-1] and value[0] in "'\"":value=value[1:-1]
                values[key]=value
        except (OSError,UnicodeError) as e:
            raise ProviderError("config","Unable to read the local .env file.") from None
    # OS environment wins, useful for a secret manager or deployment environment.
    for name in tuple(values)+("NEXUS_CODING_ORDER","NEXUS_REVIEW_ORDER","GITHUB_TOKEN","GITHUB_READ_ALLOW")+tuple(
        x.upper()+"_"+suffix for x in ENDPOINTS for suffix in ("API_KEY","MODEL","CODING_MODEL","REVIEW_MODEL","ALLOW","DAILY_LIMIT","URL","MAX_OUTPUT_TOKENS")):
        if name in os.environ:values[name]=os.environ[name]
    return values

def positive(value,default,high):
    try:return max(1,min(high,int(value)))
    except (ValueError,TypeError):return default

def daily_budget(value,default=60):
    try:return max(0,min(100000,int(value)))
    except (ValueError,TypeError):return default

def combined_budget(*values):
    return min((v for v in values if v>0),default=0)

def exhausted(count,limit):
    return limit>0 and count>=limit

def utc_day():return datetime.datetime.now(datetime.timezone.utc).date().isoformat()

def remote_url(raw):
    try:
        u=urllib.parse.urlsplit(raw)
        good=u.scheme=="https" or (u.scheme=="http" and u.hostname in {"127.0.0.1","localhost","::1"})
        if not good or not u.hostname or u.username or u.password or u.query or u.fragment or not u.path.endswith("/chat/completions"):
            return ""
        if u.port is not None and not 1<=u.port<=65535:return ""
        return raw
    except ValueError:return ""

def redact(text,env):
    for name,value in env.items():
        if name.endswith(("_API_KEY","_TOKEN","_SECRET","_PASSWORD")) and len(value)>=6:text=text.replace(value,"[REDACTED]")
    # Protect obvious private key/credential formats, even beyond configured provider keys.
    text=re.sub(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----","[REDACTED PRIVATE KEY]",text)
    return text

@dataclass(frozen=True)
class Provider:
    name:str
    endpoint:str
    key:str=field(repr=False)
    model:str
    enabled:bool
    daily_limit:int
    reason:str
    max_output_tokens:int=CLOUD_TOKEN_MAX

    @classmethod
    def load(cls,name,env,role=""):
        p=name.upper()+"_";key=env.get(p+"API_KEY","")
        default="openrouter/free" if name=="openrouter" else ""
        model=env.get(p+"MODEL",default)
        if role in CODING:model=env.get(p+"CODING_MODEL","") or model
        if role in REVIEW:model=env.get(p+"REVIEW_MODEL","") or model
        endpoint=remote_url(env.get(p+"URL","")) if name=="remote" else ENDPOINTS[name]
        reason=""
        if env.get(p+"ALLOW","").lower() not in {"true","1","yes"}:reason="Not opted in (.env ALLOW)"
        elif not key:reason="API key missing"
        elif not model or len(model)>200 or any(ord(c)<32 for c in model) or redact(model,env)!=model:reason="Model ID missing or invalid"
        elif name=="openrouter" and not (model.endswith(":free") or model=="openrouter/free"):reason="Only explicitly free OpenRouter model IDs are allowed"
        elif not endpoint:reason="Remote endpoint missing or invalid"
        return cls(name,endpoint,key,model,not reason,daily_budget(env.get(p+"DAILY_LIMIT"),30),reason,
                   max(128,positive(env.get(p+"MAX_OUTPUT_TOKENS"),CLOUD_TOKEN_MAX,CLOUD_TOKEN_MAX)))

class Usage:
    def __init__(self,store):
        self.store=store
        with store.conn() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS inference_usage(
              id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL, created TEXT NOT NULL,
              provider TEXT NOT NULL, model TEXT NOT NULL, role TEXT NOT NULL, run_id TEXT NOT NULL,
              status TEXT NOT NULL, latency_ms INTEGER NOT NULL DEFAULT 0,
              input_tokens INTEGER, output_tokens INTEGER, detail TEXT NOT NULL DEFAULT '');
            CREATE INDEX IF NOT EXISTS inference_usage_day ON inference_usage(day,provider);
            """)
            c.execute("UPDATE inference_usage SET status='interrupted',detail='Request may have reached provider; counted toward budget.' WHERE status='pending'")
    def reserve(self,p,role,run,global_limit):
        from .store import now
        today=utc_day()
        with self.store.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            total=c.execute("SELECT COUNT(*) FROM inference_usage WHERE day=?",(today,)).fetchone()[0]
            count=c.execute("SELECT COUNT(*) FROM inference_usage WHERE day=? AND provider=?",(today,p.name)).fetchone()[0]
            if exhausted(total,global_limit):raise ProviderError("budget","Daily cloud request budget reached.")
            if exhausted(count,p.daily_limit):raise ProviderError("budget","Provider daily request budget reached.")
            return c.execute("INSERT INTO inference_usage(day,created,provider,model,role,run_id,status) VALUES(?,?,?,?,?,?,'pending') RETURNING id",(today,now(),p.name,p.model,role,run)).fetchone()[0]
    def finish(self,id,status,latency,usage=None,detail=""):
        usage=usage or {}
        def n(key):
            val=usage.get(key)
            return val if type(val) is int and 0<=val<=100_000_000 else None
        self.store.run("UPDATE inference_usage SET status=?,latency_ms=?,input_tokens=?,output_tokens=?,detail=? WHERE id=?",(status,int(latency*1000),n("prompt_tokens"),n("completion_tokens"),detail[:150],id))
    def counts(self):
        return {r["provider"]:r["n"] for r in self.store.rows("SELECT provider,COUNT(*) n FROM inference_usage WHERE day=? GROUP BY provider",(utc_day(),))}
    def report_snapshot(self,limit=40):
        rows=self.store.read_batch({
            "counts":("SELECT provider,COUNT(*) n FROM inference_usage WHERE day=? GROUP BY provider",(utc_day(),)),
            "recent":("SELECT day,created,provider,model,role,run_id,status,latency_ms,input_tokens,output_tokens,detail FROM inference_usage ORDER BY id DESC LIMIT ?",(limit,))
        })
        return {r["provider"]:r["n"] for r in rows["counts"]},rows["recent"]
    def recent_success(self,p,seconds=600):
        since=(datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(seconds=seconds)).isoformat(timespec="seconds")
        return self.store.one("SELECT latency_ms FROM inference_usage WHERE provider=? AND model=? AND status='success' AND created>=? ORDER BY id DESC LIMIT 1",(p.name,p.model,since))
    def recent(self,limit=40):
        return self.store.rows("SELECT day,created,provider,model,role,run_id,status,latency_ms,input_tokens,output_tokens,detail FROM inference_usage ORDER BY id DESC LIMIT ?",(limit,))

def complete(p,messages,limit,opener,timeout=90):
    """Bounded response, no redirects/proxies, no raw provider errors or secrets in logs."""
    payload={"model":p.model,"messages":messages,"stream":False,"max_tokens":limit}
    req=urllib.request.Request(p.endpoint,data=json.dumps(payload,ensure_ascii=False).encode("utf-8"),
          headers={"Content-Type":"application/json","Authorization":"Bearer "+p.key,"Accept":"application/json","User-Agent":"AI-Orchestrator"})
    try:
        with opener.open(req,timeout=timeout) as res:
            raw=res.read(2_000_001)
            if len(raw)>2_000_000:raise ProviderError("response","Provider response too large.",30)
        response=json.loads(raw)
        choice=response["choices"][0]
        finish=choice.get("finish_reason")
        if finish in {"length","max_tokens"}:
            raise ProviderError("truncated","Output token limit reached; no incomplete content was accepted.")
        if finish in {"content_filter","safety"} or choice.get("message",{}).get("refusal"):
            raise ProviderError("filtered","Provider filtered or refused the response. Review the request; no automatic retry.")
        if finish in {"tool_calls","function_call"}:
            raise ProviderError("response","Provider requested an unsupported tool call.",30)
        answer=choice["message"]["content"]
        if not isinstance(answer,str) or not answer.strip():
            raise ProviderError("empty","Provider returned no usable text.",2)
        usage=response.get("usage",{})
        return answer.strip(),usage if isinstance(usage,dict) else {}
    except urllib.error.HTTPError as e:
        code=e.code
        if code==429:
            raw=(e.headers or {}).get("Retry-After","60")
            try:delay=max(10,int(raw))
            except (ValueError,TypeError):
                try:delay=max(10,int((parsedate_to_datetime(raw)-datetime.datetime.now(datetime.timezone.utc)).total_seconds()))
                except (ValueError,TypeError,OverflowError):delay=60
            # Preserve retry-after (including a long provider-imposed wait). Never retry 429 automatically.
            raise ProviderError("rate_limit","Provider rate limit reached.",delay) from None
        if code in (401,403):raise ProviderError("auth","Provider rejected authentication or access.",300) from None
        if code==402:raise ProviderError("billing","Provider requires payment or credits.",600) from None
        if code==404:raise ProviderError("model","Provider endpoint or model not found (HTTP 404). Check the model ID.",120) from None
        if code==408 or code==504:raise ProviderError("timeout","Provider request timed out (HTTP "+str(code)+").",2) from None
        if 500<=code<=599:raise ProviderError("upstream","Provider temporarily unavailable (HTTP "+str(code)+").",2) from None
        raise ProviderError("http","Provider rejected the request (HTTP "+str(code)+"). Check model settings.",30) from None
    except urllib.error.URLError as e:
        if isinstance(e.reason,(TimeoutError,socket.timeout)):
            raise ProviderError("timeout","Provider request timed out.",2) from None
        raise ProviderError("network","Provider connection failed (DNS, TLS, or transport).",2) from None
    except (TimeoutError,socket.timeout):raise ProviderError("timeout","Provider request timed out.",2) from None
    except OSError:raise ProviderError("network","Provider connection failed (transport).",2) from None
    except (ValueError,KeyError,IndexError,TypeError):raise ProviderError("response","Provider returned an invalid response.",30) from None
