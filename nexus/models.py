"""Local inference plus an explicitly opted-in, budgeted cloud router."""
import json, urllib.request, threading, pathlib

class ModelError(RuntimeError):
    def __init__(self,message,code="unavailable"):
        self.code=code
        super().__init__(message)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return None

# Avoid environment proxy settings and redirects that could send private prompts elsewhere.
LOCAL_HTTP=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())

class LocalGateway:
    def __init__(self):
        self.lock=threading.Lock()
        self.pipe=None
        self.pipe_key=None
    def generate(self, cfg, messages):
        with self.lock:  # single local request to stay within memory budget
            provider=cfg.get("provider","none")
            limit=int(cfg.get("max_tokens",768))
            if provider=="ollama":
                # Prevent remote connection by using a fixed loopback endpoint.
                payload={"model":cfg["model"],"messages":messages,"stream":False,"keep_alive":0 if cfg.get("coding_model") or cfg.get("review_model") else "2m","options":{"num_predict":limit,"num_ctx":4096}}
                if str(cfg["model"]).lower().endswith(("-cloud",":cloud")):raise ModelError("Choose an installed local model, not a cloud model tag.")
                req=urllib.request.Request("http://127.0.0.1:11434/api/chat",data=json.dumps(payload).encode(),headers={"Content-Type":"application/json"})
                try:
                    with LOCAL_HTTP.open(req,timeout=240) as res:
                        raw=res.read(2_000_001)
                        if len(raw)>2_000_000:raise ModelError("Model response exceeds the local response limit.")
                        result=json.loads(raw)
                    if result.get("done_reason")=="length":
                        raise ModelError("Local output token limit reached; no incomplete draft accepted.","truncated")
                    answer=result["message"]["content"].strip()
                except ModelError:raise
                except Exception as e:
                    raise ModelError(f"Ollama unavailable: {e}. Start Ollama and check the installed model name.") from e
            elif provider=="openvino":
                try:
                    import openvino_genai as ov
                except ImportError as e:
                    raise ModelError("Install openvino-genai in this Python environment first.") from e
                model=pathlib.Path(cfg["model_path"]).expanduser()
                if not model.is_dir(): raise ModelError("OpenVINO model directory does not exist.")
                key=(str(model.resolve()),cfg["device"])
                try:
                    if self.pipe_key!=key:
                        self.pipe=None; self.pipe_key=None
                        self.pipe=ov.LLMPipeline(*key); self.pipe_key=key
                    # A fresh chat per invocation prevents cross-agent cache contamination.
                    self.pipe.start_chat()
                    try:
                        prompt="\n\n".join(m["role"].upper()+": "+m["content"] for m in messages)
                        config=ov.GenerationConfig(); config.max_new_tokens=limit
                        answer=str(self.pipe.generate(prompt,config)).strip()
                    finally: self.pipe.finish_chat()
                except Exception as e: raise ModelError(f"OpenVINO inference failed: {e}. Check model compatibility and try CPU.") from e
            else:
                raise ModelError("No model connected. Open Model settings and select Ollama or OpenVINO.")
            if not answer: raise ModelError("The model returned no text. Try a higher output limit.")
            return answer

from .providers import (ENDPOINTS, LABELS, ORDER, CODING, REVIEW, Usage, Provider,
                        ProviderError, read_env, redact, complete, positive, utc_day,
                        CLOUD_TOKEN_MAX, CLOUD_TOKEN_DEFAULT, TRANSIENT)
import time, random, math

def bounded(value,default,low,high):
    try:return max(low,min(high,int(value)))
    except (TypeError,ValueError):return default

from .providers import daily_budget, combined_budget, exhausted

class Gateway:
    """Bounded cloud recovery; every actual request is reserved, including retries and probes."""
    def __init__(self,store=None,env_path=None,opener=None):
        self.store=store
        self.env_path=pathlib.Path(env_path or pathlib.Path(__file__).resolve().parent.parent/".env")
        self.usage=Usage(store) if store else None
        self.local=LocalGateway()
        self.opener=opener or LOCAL_HTTP
        self.cooldowns={}
        self.lock=threading.Lock()
        self._thread_route=threading.local()
        self._latest_route=None
        self.slots=threading.BoundedSemaphore(4)
    @property
    def last_route(self):
        return getattr(self._thread_route,"value",None)
    @last_route.setter
    def last_route(self,value):
        self._thread_route.value=value
        if value:
            with self.lock:self._latest_route=value.copy()
    def env(self):
        return read_env(self.env_path)
    def cooldown_until(self,p):
        with self.lock:return max(self.cooldowns.get(p.name,0),self.cooldowns.get((p.name,p.model),0))
    def mark_failure(self,p,e,delay=0):
        until=time.monotonic()+max(e.cooldown,delay)
        if max(e.cooldown,delay):
            # Rate limits and billing are provider-wide; model failures are isolated.
            key=p.name if e.code in {"rate_limit","billing","auth"} else (p.name,p.model)
            with self.lock:self.cooldowns[key]=max(self.cooldowns.get(key,0),until)
    def report(self,cfg):
        try:env=self.env()
        except ProviderError:env={}
        counts=self.usage.counts() if self.usage else {}
        recent=self.usage.recent() if self.usage else []
        total=sum(counts.values());limit=cfg.get("cloud_daily_limit",60);result=[]
        for name in ENDPOINTS:
            p=Provider.load(name,env)
            evidence=next((r for r in recent if r["provider"]==name and r["model"]==p.model),None)
            count=counts.get(name,0);cool=max(0,math.ceil(self.cooldown_until(p)-time.monotonic()))
            state=("disabled" if not p.enabled else "budget exhausted" if exhausted(total,limit) or exhausted(count,p.daily_limit) else
                "cooldown" if cool else "last success" if evidence and evidence["status"]=="success" else
                "needs attention" if evidence and evidence["status"] not in {"pending","success"} else "configured")
            reason=p.reason
            if p.enabled and exhausted(total,limit):reason="Global daily request budget exhausted (UTC)."
            elif p.enabled and exhausted(count,p.daily_limit):reason="Provider daily request budget exhausted (UTC)."
            elif cool:reason=f"Cooling down; retry in about {cool}s."
            elif state=="needs attention":reason=evidence.get("detail") or evidence["status"]
            result.append({"id":name,"label":LABELS[name],"model":redact(p.model,env),"configured":p.enabled,
              "status":state,"reason":reason,"calls":count,"limit":p.daily_limit,"last":evidence,
              "cooldown_seconds":cool,"max_output_tokens":p.max_output_tokens})
        return {"providers":result,"today":utc_day(),"used":total,
          "limit":limit,"consent":cfg.get("cloud_consent",False),
          "recent":recent,"last_route":self._latest_route}
    def attempt(self,p,cfg,messages,limit,timeout,role,attempt=0):
        """Apply live consent and limits at the point of transmission. Never log raw errors."""
        live=self.store.settings()
        if cfg.get("cloud_consent") is not True or live.get("cloud_consent") is not True or live.get("provider")!="hybrid":
            raise ProviderError("consent","Cloud consent has been revoked or is disabled.")
        global_limit=combined_budget(daily_budget(cfg.get("cloud_daily_limit")),daily_budget(live.get("cloud_daily_limit")))
        env_at_send=self.env()
        current=Provider.load(p.name,env_at_send,cfg.get("role",""))
        if not current.enabled or current.model!=p.model or current.key!=p.key or current.endpoint!=p.endpoint:
            raise ProviderError("config","Provider settings changed. Refresh the model route and retry.")
        if self.cooldown_until(p)>time.monotonic():
            raise ProviderError("cooldown","Provider is cooling down after a previous failure.")
        # Atomic reservation enforces all day limits even when concurrent calls pass preflight together.
        limit=min(limit,self._cloud_cap(current,cfg,live))
        id=self.usage.reserve(current,role,cfg.get("run_id",""),global_limit)
        start=time.monotonic()
        try:
            latest=self.store.settings()
            if latest.get("cloud_consent") is not True or latest.get("provider")!="hybrid":
                raise ProviderError("consent","Cloud consent revoked before request transmission.")
            # Redact the request's configured secrets and any newly loaded secrets.
            fresh_env=self.env()
            clean=[{"role":m["role"],"content":redact(redact(m["content"],env_at_send),fresh_env)} for m in messages]
            limit=min(limit,self._cloud_cap(current,cfg,latest))
            answer,usage=complete(current,clean,limit,self.opener,timeout=timeout)
        except ProviderError as e:
            self.usage.finish(id,e.code,time.monotonic()-start,detail=f"{str(e)}"[:150])
            self.mark_failure(p,e)
            raise
        except Exception:
            self.usage.finish(id,"error",time.monotonic()-start,detail="Unexpected provider failure.")
            raise ProviderError("error","Unexpected provider failure.") from None
        self.usage.finish(id,"success",time.monotonic()-start,usage,
                          detail=(f"Recovered on retry {attempt}; requested {limit} output tokens." if attempt else f"Requested {limit} output tokens."))
        safe=redact(answer,env_at_send)
        try:return redact(safe,self.env())
        except ProviderError:return safe
    def _cloud_cap(self,p,cfg,live):
        cap=min(bounded(cfg.get("cloud_output_tokens"),CLOUD_TOKEN_DEFAULT,128,CLOUD_TOKEN_MAX),
                bounded(live.get("cloud_output_tokens"),CLOUD_TOKEN_DEFAULT,128,CLOUD_TOKEN_MAX),p.max_output_tokens)
        if cfg.get("role") in {"connection_test","evaluation"}:
            return min(cap,bounded(cfg.get("max_tokens"),768,128,768),512 if cfg.get("role")=="connection_test" else 768)
        return cap
    def generate(self,cfg,messages):
        direct_probe=cfg.get("role")=="connection_test" and cfg.get("probe_provider") in ENDPOINTS
        if not self.slots.acquire(blocking=not direct_probe):
            raise ModelError("All inference slots are currently busy. Retry when a request finishes.","busy")
        try:
            self.last_route=None
            provider=cfg.get("provider","none");role=cfg.get("role","")
            if provider in ("ollama","openvino"):
                answer=self.local.generate(cfg,messages)
                self.last_route={"provider":provider,"model":cfg.get("model","") if provider=="ollama" else cfg.get("device",""),"role":role}
                return answer
            if provider!="hybrid":raise ModelError("Connect a local model or enable Hybrid in Settings.","config")
            if not self.store or not self.usage:raise ModelError("Hybrid routing requires the persistent usage store.","config")
            live=self.store.settings()
            try:env=self.env()
            except ProviderError as e:raise ModelError(str(e),e.code) from None
            order=[x.strip() for x in cfg.get("provider_order",",".join(ORDER)).split(",") if x.strip() in ORDER]
            role_order=env.get("NEXUS_CODING_ORDER","") if role in CODING else env.get("NEXUS_REVIEW_ORDER","") if role in REVIEW else ""
            if role_order:
                preferred=[x.strip() for x in role_order.split(",") if x.strip() in order]
                order=list(dict.fromkeys(preferred+order))
            isolated=cfg.get("probe_provider") in ORDER
            if isolated:order=[cfg["probe_provider"]]
            retries=0 if isolated or role in {"connection_test","evaluation"} else min(
                bounded(cfg.get("cloud_retries"),1,0,2),bounded(live.get("cloud_retries"),1,0,2))
            ceiling=min(bounded(cfg.get("cloud_timeout"),180,30,300),bounded(live.get("cloud_timeout"),180,30,300))
            # Per-socket timeout plus a best-effort operation deadline across fallback attempts.
            deadline=time.monotonic()+ (20 if direct_probe else min(600,max(120,ceiling*3)))
            errors=[];codes=[];pending=[]
            def record(name,e):
                errors.append(LABELS[name]+": "+str(e));codes.append(e.code)
            def send(p,limit,attempt=0):
                remaining=deadline-time.monotonic()
                if remaining<1:raise ProviderError("deadline","Cloud recovery time budget reached.")
                live_now=self.store.settings()
                limit=min(limit,self._cloud_cap(p,cfg,live_now))
                timeout_max=min(ceiling,bounded(live_now.get("cloud_timeout"),180,30,300))
                timeout=20 if direct_probe else min(timeout_max, max(35,30+math.ceil(limit/48)+30*attempt))
                prior=self.usage.recent_success(p)
                if prior and not direct_probe:timeout=min(timeout_max,max(timeout,math.ceil(prior["latency_ms"]/1000*2+15)))
                timeout=min(timeout,max(1,math.ceil(remaining)))
                # Cached real successes are the health check. Optional synthetic probes use no project data.
                if (cfg.get("run_id") and cfg.get("cloud_preflight",False) and live_now.get("cloud_preflight",False)
                    and not isolated and role not in {"connection_test","evaluation"} and not prior):
                    # Require room for both probe and draft. The transactional reservation remains authoritative.
                    counts=self.usage.counts()
                    if (not exhausted(counts.get(p.name,0)+1,p.daily_limit) and not exhausted(sum(counts.values())+1,combined_budget(daily_budget(cfg.get("cloud_daily_limit")),daily_budget(live_now.get("cloud_daily_limit"))))):
                        self.attempt(p,cfg,[{"role":"user","content":"Reply only with OK."}],min(512,limit),
                                     min(20,timeout),"health_check",attempt)
                        remaining=deadline-time.monotonic()
                        if remaining<1:raise ProviderError("deadline","Cloud recovery time budget reached.")
                        timeout=min(timeout,max(1,math.ceil(remaining)))
                answer=self.attempt(p,cfg,messages,limit,timeout,role,attempt)
                self.last_route={"provider":p.name,"model":redact(p.model,env),"role":role}
                return answer
            def handle(p,e,limit,attempt):
                record(p.name,e)
                if e.code=="filtered":raise ModelError(str(e),"filtered") from None
                if attempt<retries and e.code in TRANSIENT|{"truncated"}:
                    cap=self._cloud_cap(p,cfg,self.store.settings())
                    new_limit=cap if e.code=="truncated" else limit
                    if e.code=="truncated" and new_limit<=limit:return
                    # Try alternative eligible routes before a bounded exponential retry.
                    backoff=min(8,2**(attempt+1)+random.uniform(0,0.25))
                    if e.code in TRANSIENT:self.mark_failure(p,e,backoff)
                    pending.append((p,new_limit,attempt+1,time.monotonic()+backoff))
            for name in dict.fromkeys(order):
                if name in ("ollama","openvino"):
                    if name=="openvino" and not cfg.get("model_path"):continue
                    if name=="ollama" and not cfg.get("local_ollama"):continue
                    local={**cfg,"provider":name}
                    if name=="ollama":
                        override=local.get("review_model") if role in REVIEW else local.get("coding_model") if role in CODING else ""
                        if override:local["model"]=override
                    try:
                        answer=self.local.generate(local,messages)
                        self.last_route={"provider":name,"model":local.get("model","") if name=="ollama" else local.get("device",""),"role":role}
                        return answer
                    except ModelError as e:
                        record(name,ProviderError(e.code,"Local inference failed. Check installed model and local server." if e.code!="truncated" else str(e)));continue
                p=Provider.load(name,env,role)
                if not p.enabled:continue
                if time.monotonic()>=deadline:break
                cap=self._cloud_cap(p,cfg,live)
                preferred=4096 if role in CODING or cfg.get("run_id") and role=="qa" else 2048
                if role in {"connection_test","evaluation"}:preferred=cap
                if retries==0:preferred=cap
                limit=min(cap,bounded(cfg.get("cloud_output_override"),preferred,128,CLOUD_TOKEN_MAX))
                try:return send(p,limit)
                except ProviderError as e:handle(p,e,limit,0)
            while pending and time.monotonic()<deadline:
                p,limit,attempt,ready=pending.pop(0)
                active=self.store.settings()
                if active.get("provider")!="hybrid" or active.get("cloud_consent") is not True or cfg.get("cloud_consent") is not True:
                    record(p.name,ProviderError("consent","Cloud consent revoked before retry."));break
                if attempt>min(retries,bounded(active.get("cloud_retries"),1,0,2)):continue
                counts=self.usage.counts()
                if exhausted(sum(counts.values()),combined_budget(daily_budget(cfg.get("cloud_daily_limit")),daily_budget(active.get("cloud_daily_limit")))):
                    record(p.name,ProviderError("budget","Daily cloud request budget reached."));break
                if exhausted(counts.get(p.name,0),Provider.load(p.name,self.env(),role).daily_limit):
                    record(p.name,ProviderError("budget","Provider daily request budget reached."));continue
                # A sleep can wake before the monotonic cooldown expires (notably
                # on Windows), and another request can extend the circuit while we
                # wait. Recheck both clocks; never bypass a cooldown or wait beyond
                # the original bounded recovery window.
                retry_by=min(deadline,time.monotonic()+8.5)
                while True:
                    now=time.monotonic()
                    ready_at=max(ready,self.cooldown_until(p))
                    if now>=deadline or ready_at>retry_by or ready_at>=deadline:break
                    if ready_at<=now:
                        try:return send(p,limit,attempt)
                        except ProviderError as e:handle(p,e,limit,attempt)
                        break
                    time.sleep(max(.005,ready_at-now))
            code=("truncated" if "truncated" in codes else "budget" if codes and all(x=="budget" for x in codes) else
                  "transient" if any(x in TRANSIENT|{"cooldown","deadline","rate_limit"} for x in codes) else "unavailable")
            message="No eligible model returned a response. "+("; ".join(dict.fromkeys(errors)) if errors else "Check .env opt-ins, model IDs, cloud consent and local settings.")
            raise ModelError(message,code)
        finally:self.slots.release()
