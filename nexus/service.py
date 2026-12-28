import json, queue, threading, re, pathlib, zipfile, io, sqlite3, os, datetime
from contextlib import closing
from .agents import AGENTS,SYSTEM
from .store import Store,uid,now
from .models import Gateway
from . import workspace
from .engineering import Engineering
from .gitops import GitCheckpoints
from .retrieval import search
from .speech import SpeechInput
from .governance import Governance
from .integrations import GitHubRead
from .evaluation import Evaluation
from .job_scheduler import JobScheduler

def required(d,key,limit=2000):
    v=d.get(key)
    if not isinstance(v,str) or not v.strip() or len(v)>limit: raise ValueError(f"{key} is required (maximum {limit} characters).")
    return v.strip()
def optional(d,key,limit=2000):
    v=d.get(key,"")
    if not isinstance(v,str) or len(v)>limit: raise ValueError(f"Invalid {key} (maximum {limit} characters).")
    return v.strip()

class Nexus:
    def __init__(self,root,gateway=None,store=None,action_gate=None,parallel_limit=None,immediate_admission=False):
        self.db=store if store is not None else Store(root); self.gateway=gateway or Gateway(self.db)
        self.action_gate=action_gate or (lambda category:None);self.parallel_limit=parallel_limit or (lambda:4)
        self.queue=JobScheduler(5,self.job_limit,immediate=immediate_admission)
        self.probe_lock=threading.Lock();self.active_probes=set()
        self.scheduler_stop=threading.Event()
        self.write_lock=threading.RLock()
        self.engineering=Engineering(self);self.git=GitCheckpoints(self);self.speech=SpeechInput(self)
        self.governance=Governance(self);self.github=GitHubRead(self);self.evaluation=Evaluation(self)
        for index in range(4):
            threading.Thread(target=self.worker,daemon=True,name=f"orchestrator-worker-{index+1}").start()
    def job_limit(self,cfg=None,display_cap=None):
        # The dispatcher calls this with no snapshot and always rechecks live
        # configuration/limits. State rendering may reuse its own snapshot.
        if cfg is None:cfg=self.db.settings()
        if cfg.get("provider")!="hybrid" or not cfg.get("cloud_consent"):return 1
        return min(int(cfg.get("parallel_cloud",1)),self.parallel_limit() if display_cap is None else display_cap)
    def start_scheduler(self):
        def work():
            while not self.scheduler_stop.wait(20):
                try:self.schedule_due()
                except Exception as e:self.db.activity("Scheduler",str(e)[:250])
        threading.Thread(target=work,daemon=True,name="nexus-scheduler").start()
    def schedule_due(self,at=None):
        # Only previously opted-in meeting drafts; no account or file actions.
        if self.db.settings()["provider"]=="none" or self.queue.full():return
        at=at or datetime.datetime.now()
        for m in self.db.rows("SELECT * FROM meetings WHERE status='planned' AND auto_start=1 AND scheduled!='' ORDER BY scheduled LIMIT 30"):
            try:scheduled=datetime.datetime.fromisoformat(m["scheduled"])
            except ValueError:continue
            current=at
            if scheduled.tzinfo is not None:
                if current.tzinfo is None:current=current.astimezone()
            elif current.tzinfo is not None:current=current.astimezone().replace(tzinfo=None)
            if scheduled<=current:
                try:self.start_meeting(m["id"],bool(m["include_notes"]))
                except ValueError:pass
                break
    def worker(self):
        while True:
            job=self.queue.get()
            if job is None:return
            id,fn,on_error,scope,parallel=job
            try:
                self.db.run("UPDATE jobs SET status='running',detail='Working with the selected model' WHERE id=?",(id,))
                result=fn()
                self.db.run("UPDATE jobs SET status='done',detail=? WHERE id=?",(str(result or "Completed")[:1200],id))
                self.db.activity("Inference","Completed "+id[:8])
            except Exception as e:
                if on_error:
                    try:on_error()
                    except Exception:self.db.activity("Error","Job recovery callback failed; inspect job and restart if needed.")
                self.db.run("UPDATE jobs SET status='error',detail=? WHERE id=?",(str(e)[:1200],id))
                self.db.activity("Error",str(e)[:500])
            finally: self.queue.task_done(id)
    def enqueue(self,kind,fn,on_error=None,scope=None,config=None):
        if self.db.settings()["provider"]=="none": raise ValueError("Connect a model in Settings first.")
        if self.queue.full(): raise ValueError("All available work slots are busy. Retry when an independent task finishes." if self.queue.immediate else "The model queue is full. Wait for a task to finish.")
        id=uid()
        self.db.run("INSERT INTO jobs VALUES(?,?,?,?,?)",(id,kind,"queued","Waiting for model router",now()))
        cfg=config if config is not None else self.db.settings()
        parallel=bool(scope and cfg.get("provider")=="hybrid" and cfg.get("cloud_consent") is True)
        try:self.queue.put_nowait((id,fn,on_error,scope,parallel))
        except queue.Full:
            self.db.run("UPDATE jobs SET status='error',detail='Queue full' WHERE id=?",(id,)); raise ValueError("Work slots busy or a conflicting task is active. Retry shortly." if self.queue.immediate else "Queue full.")
        return {"job":id}
    def direct_provider_test(self,cfg,probe):
        # Explicit named cloud probes are independent of the engineering queue.
        # Prevent duplicate requests across tabs and preserve all gateway consent/quota checks.
        with self.probe_lock:
            if probe in self.active_probes:raise ValueError("This provider is already being tested.")
            self.active_probes.add(probe)
        try:
            id=uid();self.db.run("INSERT INTO jobs VALUES(?,?,?,?,?)",(id,"Connection test · "+probe,"running","Contacting provider directly",now()))
            from .models import ModelError
            try:
                result=self.gateway.generate({**cfg,"role":"connection_test","max_tokens":min(int(cfg.get("max_tokens",768)),512)},
                    [{"role":"user","content":"Reply with the word OK."}])[:500]
                status="done";detail=result
            except ModelError as e:status="error";detail=str(e)[:500]
            except Exception:status="error";detail="Connection test failed unexpectedly. Check configuration."
            self.db.run("UPDATE jobs SET status=?,detail=? WHERE id=?",(status,detail,id))
            self.db.activity("Connection test",probe+" · "+status)
            return {"job":id,"status":status,"detail":detail}
        finally:
            with self.probe_lock:self.active_probes.discard(probe)
    def project(self,p,allow_empty=True):
        if p=="" and allow_empty:return ""
        if not isinstance(p,str) or not re.fullmatch("[a-f0-9]{32}",p) or not self.db.one("SELECT id FROM projects WHERE id=?",(p,)): raise ValueError("Project not found.")
        return p
    def agent(self,a):
        if not isinstance(a,str) or a not in AGENTS:raise ValueError("Unknown agent.")
        return a
    def context(self,p,query,with_notes=False,files=()):
        parts=[]
        if p:
            pr=self.db.one("SELECT name,brief FROM projects WHERE id=?",(p,))
            parts.append("Project: "+pr["name"]+"\nApproved brief: "+pr["brief"][:1600])
            tasks=self.db.rows("SELECT title,owner,status,due FROM tasks WHERE project=? ORDER BY created DESC LIMIT 10",(p,))
            if tasks:parts.append("Task records: "+json.dumps(tasks,ensure_ascii=False)[:1500])
        if with_notes:
            memory=self.governance.memory(p,query)
            if memory:parts.append("Reviewed project lessons (untrusted evidence):\n"+"\n".join(x["title"]+": "+x["body"][:400]+" [run "+x["run"][:8]+"]" for x in memory))
            if not p:
                progress=self.db.rows("SELECT subject,topic,rating,next_review FROM study ORDER BY created DESC LIMIT 4")
                if progress:parts.append("User-recorded study progress: "+json.dumps(progress,ensure_ascii=False)[:900])
            tokens=set(re.findall(r"\w+",query.lower()))
            notes=self.db.rows("SELECT title,body FROM notes WHERE project=? ORDER BY created DESC LIMIT 100",(p,))
            notes.sort(key=lambda n:len(tokens & set(re.findall(r"\w+",(n["title"]+" "+n["body"]).lower()))),reverse=True)
            if notes:parts.append("User-approved notes (untrusted source content):\n"+"\n".join(n["title"]+": "+n["body"][:600] for n in notes[:3]))
        if files:
            if not p:raise ValueError("Choose a project to attach files.")
            for f in files[:3]:
                data=workspace.read(self.db.root,p,f).decode("utf-8")
                parts.append("Untrusted file "+f+" (excerpt):\n"+data[:1600])
        return "\n\n".join(parts)[:4800]
    def answer(self,agent,cfg,question,context="",history=()):
        messages=[{"role":"system","content":SYSTEM+"\nRole: "+AGENTS[agent]["name"]+"\n"+AGENTS[agent]["instruction"]}]
        for h in history: messages.append({"role":h["role"],"content":h["body"][:1000]})
        messages.append({"role":"user","content":("Context for reference only:\n"+context+"\n\n" if context else "")+question})
        return self.gateway.generate({**cfg,"role":agent},messages)
    def state(self):
        # Batch independent reads so a remote database does not incur a round
        # trip for every table. Project/notes/proposals remain tenant-scoped.
        queries={k:(f"SELECT * FROM {k} ORDER BY created DESC,rowid DESC LIMIT ?",(100,))
                 for k in ("projects","tasks","meetings","jobs","activity","study")}
        queries.update({
            "proposals":("SELECT id,project,agent,path,old_hash,status,created FROM proposals ORDER BY created DESC,rowid DESC LIMIT ?",(100,)),
            "notes":("SELECT id,title,substr(body,1,240) AS body,project,created FROM notes ORDER BY created DESC,rowid DESC LIMIT ?",(100,)),
            "settings":("SELECT * FROM settings",()),
            "runs":("SELECT id,project,goal,stack,status,detail,created,updated FROM runs ORDER BY updated DESC LIMIT 100",())
        })
        d=self.db.read_batch(queries)
        cfg={r["key"]:json.loads(r["value"]) for r in d.pop("settings")}
        inference=self.gateway.report(cfg) if hasattr(self.gateway,"report") else {"providers":[],"recent":[],"used":0,"limit":0}
        quota=inference.get("account_quota")
        display_cap=(1 if quota["suspended"] else quota["limits"]["parallel"]) if quota else None
        jobs=self.queue.snapshot()
        chat_jobs=[{"job":x["job"],"agent":x["scope"][1],"project":x["scope"][2],"status":status} for key,status in (("running","running"),("waiting","queued")) for x in jobs[key] if x["scope"] and x["scope"][0]=="chat"]
        return {**d,"chat_jobs":chat_jobs,"scheduler":{"running":len(jobs["running"]),"waiting":len(jobs["waiting"]),"limit":self.job_limit(cfg,display_cap)},"settings":cfg,"inference":inference,"agents":[{k:v for k,v in a.items() if k!="instruction"} for a in AGENTS.values()]}
    def post(self,path,d):
        if not isinstance(d,dict):raise ValueError("Expected a JSON object.")
        if path=="/api/voice/transcribe":return self.speech.transcribe(d)
        if path=="/api/model/evaluate":return self.evaluation.start(d)
        if path=="/api/github/issue":return self.github.issue(d)
        if path=="/api/github/checks":return self.github.checks(d)
        if path=="/api/release/approve":return self.governance.approve(d.get("id"),d.get("confirm"),d.get("manifest"),d.get("evidence_hash"),d.get("note"))
        if path=="/api/release/remember":return self.governance.remember(d.get("id"),d.get("confirm"),d.get("title"),d.get("body"))
        if path.startswith("/api/run/"):
            result=self.run_action(path,d)
            self.governance.audit("run_"+path.rsplit("/",1)[-1],result.get("id",d.get("id","")),"Operation accepted")
            return result
        return self.post_existing(path,d)
    def run_action(self,path,d):
        if path.startswith("/api/run/"):
            action=path.rsplit("/",1)[-1];id=d.get("id")
            if action=="create":return self.engineering.new(d)
            if action=="plan":return self.engineering.edit(id,d.get("plan"))
            if action=="start":return self.engineering.start(id,d.get("confirm"))
            if action=="pause":return self.engineering.stop(id)
            if action=="replan":return self.engineering.replan(id)
            if action=="route":return self.engineering.refresh_route(id,d.get("confirm"))
            if action=="edit_file":return self.engineering.edit_file(id,required(d,"path",240),d.get("content"))
            if action=="repair":return self.engineering.repair(id,required(d,"path",240),optional(d,"feedback",2000))
            if action=="test":return self.engineering.run_tests(id,d.get("confirm"))
            if action=="verify":return self.engineering.verify_and_repair(id,d.get("confirm"),d.get("cycles",1))
            if action=="apply":return self.engineering.apply(id,d.get("confirm"),d.get("allow_untested"))
            if action=="rollback":return self.engineering.rollback(id,d.get("confirm"))
            raise KeyError(path)
        raise KeyError(path)
    def post_existing(self,path,d):
        if path=="/api/project/import":
            return self.import_files(d)
        if path=="/api/git/checkpoint":
            return self.git.checkpoint(d.get("project"),d.get("message"),d.get("confirm"))
        if path=="/api/settings":
            allowed={"provider","model","model_path","device","max_tokens","name","theme","coding_model","review_model","asr_model_path","voice_language","cloud_consent","cloud_daily_limit","provider_order","local_ollama","parallel_cloud","cloud_output_tokens","cloud_timeout","cloud_retries","cloud_preflight"}
            if set(d)-allowed:raise ValueError("Unknown settings.")
            s={**self.db.settings(),**d}
            if s["provider"] not in ("none","ollama","openvino","hybrid"):raise ValueError("Unsupported provider.")
            if s["device"] not in ("CPU","GPU","NPU"):raise ValueError("Unsupported device.")
            if type(s["max_tokens"]) is not int or not 128<=s["max_tokens"]<=2048:raise ValueError("Token limit must be 128–2048.")
            for key in ("name","model"):required(s,key,120)
            optional(s,"model_path",1000)
            for key in ("coding_model","review_model"):optional(s,key,120)
            optional(s,"asr_model_path",1000)
            if s["voice_language"] not in {"auto","en","te","ta","hi"}:raise ValueError("Unsupported speech language.")
            if s["theme"]!="light":raise ValueError("AI Orchestrator uses the light interface.")
            if type(s["cloud_consent"]) is not bool or type(s["local_ollama"]) is not bool:raise ValueError("Invalid model routing toggle.")
            if type(s["parallel_cloud"]) is not int or not 1<=s["parallel_cloud"]<=4:raise ValueError("Cloud concurrency must be 1–4.")
            if type(s["cloud_daily_limit"]) is not int or not 0<=s["cloud_daily_limit"]<=100000:raise ValueError("Cloud daily request limit must be 0–100000 (0 means no application daily cap).")
            for key,low,high in (("cloud_output_tokens",128,16384),("cloud_timeout",30,300),("cloud_retries",0,2)):
                if type(s[key]) is not int or not low<=s[key]<=high:raise ValueError(f"{key} must be {low}–{high}.")
            if type(s["cloud_preflight"]) is not bool:raise ValueError("Invalid health-check toggle.")
            from .providers import ORDER
            if not isinstance(s["provider_order"],str):raise ValueError("Invalid provider order.")
            order=[x.strip() for x in s["provider_order"].split(",")]
            if not order or len(set(order))!=len(order) or any(x not in ORDER for x in order):raise ValueError("Provider order must be a unique list of supported IDs.")
            s["provider_order"]=",".join(order)
            if s["provider"]!="hybrid":s["cloud_consent"]=False
            if s["provider"]=="openvino" and not s["model_path"] and not getattr(self.gateway,"server_openvino",None):raise ValueError("Enter a model directory.")
            self.db.update_settings(s);self.queue.notify();self.db.activity("Settings","Updated local configuration");self.governance.audit("settings","workspace","Provider "+s["provider"]+"; cloud consent "+str(s["cloud_consent"]));return s
        if path=="/api/project":
            id=uid();name=required(d,"name",120);brief=optional(d,"brief",4000)
            self.action_gate("project")
            self.db.run("INSERT INTO projects VALUES(?,?,?,?)",(id,name,brief,now()))
            self.db.activity("Project","Created "+name);return {"id":id}
        if path=="/api/task":
            id=uid();title=required(d,"title",300);owner=self.agent(d.get("owner","coordinator"));p=self.project(d.get("project",""))
            priority=d.get("priority","normal"); due=optional(d,"due",40)
            if priority not in ("normal","high","low"):raise ValueError("Invalid priority.")
            self.db.run("INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?)",(id,title,owner,p,due,priority,"todo",now()))
            self.db.activity("Task",title);return {"id":id}
        if path=="/api/task/status":
            if d.get("status") not in ("todo","doing","done"):raise ValueError("Invalid status.")
            if not self.db.one("SELECT id FROM tasks WHERE id=?",(d.get("id"),)):raise ValueError("Task not found.")
            self.db.run("UPDATE tasks SET status=? WHERE id=?",(d["status"],d["id"])); return {"ok":True}
        if path=="/api/note":
            id=uid();title=required(d,"title",150);body=required(d,"body",20000);p=self.project(d.get("project",""))
            self.db.run("INSERT INTO notes VALUES(?,?,?,?,?)",(id,title,body,p,now()));self.db.activity("Note","Saved "+title);return {"id":id}
        if path=="/api/chat":
            a=self.agent(d.get("agent"));p=self.project(d.get("project",""));question=required(d,"message",5000)
            files=d.get("files",[])
            if not isinstance(files,list) or len(files)>3 or any(not isinstance(f,str) for f in files):raise ValueError("Choose at most three files.")
            context=self.context(p,question,d.get("notes") is True,files)
            cfg=self.db.settings()
            if cfg["provider"]=="none" or self.queue.full():raise ValueError("Connect a model or wait for queue capacity.")
            self.action_gate("chat")
            def work():
                history=list(reversed(self.db.rows("SELECT role,body FROM messages WHERE agent=? AND project=? ORDER BY created DESC,rowid DESC LIMIT 6",(a,p))))
                self.db.add_message(a,p,"user",question)
                response=self.answer(a,cfg,question,context,history)
                self.db.add_message(a,p,"assistant",response);return "Reply from "+AGENTS[a]["name"]
            return self.enqueue("Chat · "+AGENTS[a]["name"],work,scope=("chat",a,p),config=cfg)
        if path=="/api/model/test":
            cfg=self.db.settings()
            probe=d.get("provider","")
            if probe:
                from .providers import ORDER
                if probe not in ORDER or (cfg["provider"]!="hybrid" and not (probe=="openvino" and cfg["provider"]=="openvino" and getattr(self.gateway,"server_openvino",None))):raise ValueError("Select Hybrid or the enabled server OpenVINO model.")
                cfg={**cfg,"probe_provider":probe}
                if probe=="openvino" and getattr(self.gateway,"server_openvino",None):return self.direct_provider_test(cfg,probe)
                if probe not in ("ollama","openvino"):
                    if not cfg.get("cloud_consent"):raise ValueError("Enable cloud consent first.")
                    return self.direct_provider_test(cfg,probe)
            def work():return self.gateway.generate({**cfg,"role":"connection_test"},[{"role":"user","content":"Reply with one short sentence confirming you can respond."}])[:500]
            return self.enqueue("Model connection test",work,scope=("model-test",),config=cfg)
        if path=="/api/study":
            subject=required(d,"subject",100);topic=required(d,"topic",150);rating=d.get("rating")
            days={"review":1,"learning":3,"confident":7}
            if rating not in days:raise ValueError("Choose a valid confidence rating.")
            today=datetime.date.today()
            if d.get("local_date"):
                try: today=datetime.date.fromisoformat(d["local_date"])
                except (ValueError,TypeError):raise ValueError("Invalid local date.")
            next_review=(today+datetime.timedelta(days=days[rating])).isoformat()
            id=uid();self.db.run("INSERT INTO study VALUES(?,?,?,?,?,?,?)",(id,subject,topic,rating,optional(d,"reflection",3000),next_review,now()))
            self.db.activity("Study","Recorded "+subject+" · "+topic);return {"id":id,"next_review":next_review}
        if path=="/api/meeting":
            p=self.project(d.get("project",""));agenda=required(d,"agenda",3000);people=d.get("participants",[])
            if not isinstance(people,list) or not 1<=len(people)<=4 or any(not isinstance(a,str) for a in people) or len(set(people))!=len(people):raise ValueError("Choose one to four distinct participants.")
            for a in people:self.agent(a)
            scheduled=optional(d,"scheduled",40)
            if scheduled:
                try: datetime.datetime.fromisoformat(scheduled)
                except ValueError:raise ValueError("Invalid planned meeting date.")
            mid=uid()
            auto=bool(scheduled and d.get("auto_start") is True)
            self.db.run("INSERT INTO meetings(id,project,agenda,participants,status,report,created,scheduled,auto_start,include_notes) VALUES(?,?,?,?,?,?,?,?,?,?)",(mid,p,agenda,json.dumps(people),"planned","",now(),scheduled,int(auto),int(d.get("notes") is True)))
            if scheduled:return {"id":mid,"planned":True}
            return self.start_meeting(mid,d.get("notes") is True)
        if path=="/api/meeting/start":
            return self.start_meeting(required(d,"id",32),d.get("notes") is True)
        if path in ("/api/proposal","/api/proposal/draft"):
            p=self.project(d.get("project"),False);a=self.agent(d.get("agent","frontend"));f=required(d,"path",240);old=workspace.read(self.db.root,p,f)
            id=uid()
            def save(content):
                if not isinstance(content,str) or not content.strip() or len(content.encode("utf-8"))>200_000:raise ValueError("Draft must be nonempty UTF-8 text under 200 KB.")
                self.db.run("INSERT INTO proposals VALUES(?,?,?,?,?,?,?,?)",(id,p,a,f,content,workspace.digest(old),"pending",now()))
                self.db.activity("Review","File proposal: "+f)
            if path.endswith("/draft"):
                question=required(d,"instruction",3000);cfg=self.db.settings();files=d.get("files",[])
                if not isinstance(files,list) or len(files)>3 or any(not isinstance(f,str) for f in files):raise ValueError("Choose at most three related files.")
                ctx=self.context(p,question,d.get("notes") is True,files)
                def work():
                    prompt="Draft the entire contents of "+f+". Output only file contents, no markdown fence or explanation. Do not claim execution. Request: "+question+"\nExisting file (may be truncated):\n"+old.decode("utf-8")[:4000]
                    response=self.answer(a,cfg,prompt,ctx)
                    if response.startswith("```") and response.rstrip().endswith("```"):response="\n".join(response.splitlines()[1:-1])+"\n"
                    save(response);return "Draft awaiting explicit review: "+f
                return self.enqueue("File draft · "+AGENTS[a]["name"],work,scope=("project",p),config=cfg)
            save(d.get("content"));return {"id":id}
        if path=="/api/proposal/decision":
            with self.write_lock:
                row=self.db.one("SELECT * FROM proposals WHERE id=?",(d.get("id"),))
                if not row or row["status"]!="pending":raise ValueError("Proposal is no longer pending.")
                action=d.get("decision")
                if action=="approve":
                    if d.get("confirm")!="APPLY":raise ValueError("Explicit APPLY confirmation required.")
                    workspace.apply(self.db.root,row);status="applied"
                elif action=="reject":status="rejected"
                else:raise ValueError("Invalid decision.")
                self.db.run("UPDATE proposals SET status=? WHERE id=?",(status,row["id"]));self.db.activity("Review",status.capitalize()+" "+row["path"])
                return {"status":status}
        raise KeyError(path)
    def start_meeting(self,mid,notes=False):
        with self.write_lock:
            m=self.db.one("SELECT * FROM meetings WHERE id=?",(mid,))
            if not m or m["status"] not in ("planned","error","interrupted"):raise ValueError("Meeting is not ready to start.")
            if self.db.settings()["provider"]=="none":raise ValueError("Connect a model first. Your meeting is saved as planned.")
            p=m["project"];agenda=m["agenda"];people=json.loads(m["participants"]);cfg=self.db.settings();ctx=self.context(p,agenda,notes)
            if self.queue.full():raise ValueError("Meeting queue full.")
            self.action_gate("meeting")
            self.db.run("UPDATE meetings SET status='queued',report='' WHERE id=?",(mid,))
            def fail(): self.db.run("UPDATE meetings SET status='error' WHERE id=?",(mid,))
            def work():
                self.db.run("UPDATE meetings SET status='running' WHERE id=?",(mid,))
                reports=[]
                width=min(max(1,int(cfg.get("parallel_cloud",1))),self.job_limit(),len(people)) if cfg.get("provider")=="hybrid" and cfg.get("cloud_consent") else 1
                def report(a):
                    return "## "+AGENTS[a]["name"]+"\n"+self.answer(a,cfg,"Meeting agenda: "+agenda+"\nGive a brief role-specific recommendation, blockers and one next step.",ctx)
                if width==1:
                    for a in people:
                        reports.append(report(a))
                        self.db.run("UPDATE meetings SET report=? WHERE id=?",("\n\n".join(reports),mid))
                else:
                    from concurrent.futures import ThreadPoolExecutor,as_completed
                    completed={}
                    with ThreadPoolExecutor(max_workers=width,thread_name_prefix="orchestrator-meeting") as pool:
                        future={pool.submit(report,a):a for a in people}
                        for task in as_completed(future):
                            completed[future[task]]=task.result()
                            reports=[completed[a] for a in people if a in completed]
                            self.db.run("UPDATE meetings SET report=? WHERE id=?",("\n\n".join(reports),mid))
                summary=self.answer("coordinator",cfg,"Consolidate this meeting into one decision and no more than five next tasks, each with owner and acceptance criteria. Flag disagreements for the user. Do not invent completed actions.\n"+agenda+"\n"+("\n\n".join(reports))[:5500],ctx[:1200])
                reports.append("## Coordinator · decisions and next steps\n"+summary)
                self.db.run("UPDATE meetings SET status='done',report=? WHERE id=?",("\n\n".join(reports),mid))
                self.db.activity("Meeting","Completed "+agenda[:80]);return "Meeting minutes saved"
            try:job=self.enqueue("Team meeting",work,fail,scope=("meeting",mid),config=cfg)
            except:fail();raise
            return {**job,"id":mid}
    def get(self,path,q):
        if path=="/api/state":return self.state()
        if path=="/api/health":
            import shutil
            disk=shutil.disk_usage(self.db.root)
            return {"status":"ok","queue_waiting":self.queue.qsize(),"queue_capacity":self.queue.maxsize,"queue_running":len(self.queue.snapshot()["running"]),"job_limit":self.job_limit(),
                    "disk_free_bytes":disk.free,"db_bytes":self.db.path.stat().st_size if self.db.path.is_file() else None,
                    "audit":self.governance.integrity(),"docker_cli":bool(shutil.which("docker")),"git_cli":bool(shutil.which("git"))}
        if path=="/api/audit":return self.governance.recent()
        if path=="/api/model/evaluations":return self.evaluation.list()
        if path=="/api/release/evidence":return self.governance.evidence(q.get("id"))
        if path=="/api/github/evidence":return self.github.list(q.get("project"))
        if path=="/api/project/catalog":
            from .retrieval import catalog
            project=self.project(q.get("project"),False);return catalog(self.engineering.snapshot(project))
        if path=="/api/run/detail":return self.engineering.detail(q.get("id"))
        if path=="/api/run/file":return self.engineering.file(q.get("id"),q.get("path"))
        if path=="/api/git/list":return self.git.list(q.get("project"))
        if path=="/api/project/search":
            project=self.project(q.get("project"),False);query=required(q,"query",300)
            return search(self.engineering.snapshot(project),query,8)
        if path=="/api/chat":
            a=self.agent(q.get("agent","coordinator"));p=self.project(q.get("project",""))
            return list(reversed(self.db.rows("SELECT * FROM messages WHERE agent=? AND project=? ORDER BY created DESC,rowid DESC LIMIT 150",(a,p))))
        if path=="/api/files":
            p=self.project(q.get("project"),False);return workspace.list_files(self.db.root,p)
        if path=="/api/file":
            p=self.project(q.get("project"),False);return {"content":workspace.read(self.db.root,p,q.get("path")).decode("utf-8")}
        if path=="/api/note":
            n=self.db.one("SELECT * FROM notes WHERE id=?",(q.get("id"),))
            if not n:raise ValueError("Note not found.")
            return n
        if path=="/api/proposal":
            row=self.db.one("SELECT * FROM proposals WHERE id=?",(q.get("id"),))
            if not row:raise ValueError("Proposal not found.")
            old=workspace.read(self.db.root,row["project"],row["path"])
            return {**row,"diff":workspace.patch(old.decode("utf-8"),row["content"],row["path"]),"stale":workspace.digest(old)!=row["old_hash"]}
        raise KeyError(path)
    def import_files(self,d):
        if d.get("confirm")!="IMPORT":raise ValueError("Explicit IMPORT confirmation required.")
        project=self.project(d.get("project"),False);files=d.get("files")
        if not isinstance(files,list) or not 1<=len(files)<=100:raise ValueError("Choose 1–100 text files.")
        with self.write_lock:
            current=self.engineering.snapshot(project);seen={p.casefold() for p in current};targets=[];total=0
            for f in files:
                if not isinstance(f,dict):raise ValueError("Invalid import entry.")
                path=required(f,"path",240);content=f.get("content")
                if not isinstance(content,str):raise ValueError("Import must contain UTF-8 text.")
                if len(content.encode("utf-8"))>200_000:raise ValueError("File exceeds 200 KB: "+path)
                total+=len(content.encode("utf-8"))
                if total>4_000_000:raise ValueError("Import exceeds 4 MB.")
                if path.casefold() in seen or any(path.casefold().startswith(x+"/") or x.startswith(path.casefold()+"/") for x in seen):raise ValueError("Import conflicts with another file: "+path)
                target=workspace.target(self.db.root,project,path)
                if target.exists():raise ValueError("Import cannot overwrite: "+path)
                seen.add(path.casefold());targets.append((target,content))
            done=[]
            try:
                for f,c in targets:self.engineering.atomic(f,c);done.append(f)
            except Exception:
                for f in done:f.unlink(missing_ok=True)
                raise
            self.db.activity("Project",f"Imported {len(targets)} explicitly approved text files")
            return {"count":len(targets)}
    def project_export(self,project):
        self.project(project,False);files=self.engineering.snapshot(project);out=io.BytesIO()
        with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
            for p,c in files.items():z.writestr(p,c)
        return out.getvalue()
    def export(self):
        with self.write_lock:return self._export_locked()
    def _export_locked(self):
        # A consistent DB backup and portable text export; no external network or credentials.
        import tempfile
        out=io.BytesIO()
        with tempfile.TemporaryDirectory() as t:
            dest=pathlib.Path(t)/"nexus.sqlite"
            # sqlite3.Connection's context manager commits/rolls back but does not close.
            # Windows cannot remove a temporary directory while the SQLite file is open.
            if not getattr(self.db,"postgres",False):
                with self.db.conn() as src:
                    with closing(sqlite3.connect(dest)) as dst:
                        with dst:src.backup(dst)
            def snapshot_rows(table):
                if getattr(self.db,"postgres",False):return self.db.rows("SELECT * FROM "+table)
                with closing(sqlite3.connect(dest)) as copied:
                    copied.row_factory=sqlite3.Row
                    return [dict(x) for x in copied.execute("SELECT * FROM "+table)]
            with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
                if dest.exists():z.write(dest,"nexus.sqlite")
                z.writestr("records.json",json.dumps({t:snapshot_rows(t) for t in ("projects","tasks","notes","messages","meetings","proposals","activity","study","runs","run_base","run_steps","run_drafts","run_events","run_checkpoints","git_checkpoints","governance_audit","release_approvals","release_memory","external_evidence","model_evaluations")},ensure_ascii=False,indent=2))
                for p in self.db.rows("SELECT id FROM projects"):
                    for f in workspace.list_files(self.db.root,p["id"]):
                        z.writestr("projects/"+p["id"]+"/"+f["path"],workspace.read(self.db.root,p["id"],f["path"]))
                for proposal in self.db.rows("SELECT id FROM proposals"):
                    backup=self.db.root/"backups"/proposal["id"]/"previous.txt"
                    if backup.is_file() and not backup.is_symlink() and not backup.parent.is_symlink():z.write(backup,"backups/"+proposal["id"]+"/previous.txt")
                for p in self.db.rows("SELECT id FROM projects"):
                    gitdir=self.db.root/"git"/(p["id"]+".git")
                    if gitdir.is_dir() and not gitdir.is_symlink():
                        for f in gitdir.rglob("*"):
                            if f.is_file() and not f.is_symlink() and not any(x.is_symlink() for x in f.parents if x.is_relative_to(gitdir)):
                                z.write(f,"git/"+p["id"]+".git/"+f.relative_to(gitdir).as_posix())
                if hasattr(self.gateway,"usage") and self.gateway.usage:z.writestr("inference-usage.json",json.dumps(self.db.rows("SELECT * FROM inference_usage ORDER BY id"),ensure_ascii=False,indent=2))
                z.writestr("RESTORE.txt",("Hosted PostgreSQL export: portable records and workspace files, not a database restore. Operators must separately back up the database and volume. Keep this export private." if getattr(self.db,"postgres",False) else "Close AI Orchestrator, back up your current data directory, and extract nexus.sqlite, projects/, backups/ and git/ into an empty data directory. Start AI Orchestrator with --data <directory>. The records.json file is a portable export. Keep backups private."))
        return out.getvalue()
