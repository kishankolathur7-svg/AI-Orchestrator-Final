"""Explicit read-only GitHub issue/check integration, never pushes/deploys.
All data returned by remote systems is untrusted evidence.
"""
import json,os,re,pathlib,urllib.request,urllib.error
from .models import LOCAL_HTTP
from .providers import read_env
from .store import uid,now

def repository(owner,repo):
    if not isinstance(owner,str) or not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})",owner):raise ValueError("Invalid GitHub owner.")
    if not isinstance(repo,str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}",repo) or repo in (".",".."):raise ValueError("Invalid GitHub repository.")
    return owner+"/"+repo

class GitHubRead:
    def __init__(self,app,opener=None,env_path=None):
        self.app=app;self.db=app.db;self.opener=opener or LOCAL_HTTP
        self.env_path=pathlib.Path(env_path or pathlib.Path(__file__).resolve().parent.parent/".env")
        self.db.run("""CREATE TABLE IF NOT EXISTS external_evidence(
          id TEXT PRIMARY KEY, project TEXT NOT NULL, kind TEXT NOT NULL, source TEXT NOT NULL,
          data TEXT NOT NULL, created TEXT NOT NULL)""")
    def config(self):
        values=read_env(self.env_path)
        token=os.environ.get("GITHUB_TOKEN",values.get("GITHUB_TOKEN",""))
        allow=os.environ.get("GITHUB_READ_ALLOW",values.get("GITHUB_READ_ALLOW","false"))
        return token if allow.lower() in {"1","true","yes"} and token and len(token)<500 else ""
    def fetch(self,path):
        token=self.config()
        if not token:raise ValueError("Set GITHUB_TOKEN and GITHUB_READ_ALLOW=true in your private .env for read-only requests.")
        req=urllib.request.Request("https://api.github.com"+path,headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","User-Agent":"Nexus-Engineering"})
        try:
            with self.opener.open(req,timeout=25) as res:
                raw=res.read(750001)
                if len(raw)>750000:raise ValueError("GitHub response exceeds local limit.")
            data=json.loads(raw)
            if not isinstance(data,dict):raise ValueError("Unexpected GitHub response.")
            return data
        except urllib.error.HTTPError as e:raise ValueError("GitHub read failed (HTTP "+str(e.code)+"). Check token permissions and access.") from None
        except (OSError,TimeoutError):raise ValueError("GitHub connection failed; no changes made.") from None
    def save(self,project,kind,source,data):
        from .providers import redact
        # Do not persist configured tokens in remotely returned issue bodies.
        env=read_env(self.env_path)
        token=self.config()
        clean=redact(json.dumps(data,ensure_ascii=False),env)
        if token and len(token)>5:clean=clean.replace(token,"[REDACTED]")
        id=uid()
        self.db.run("INSERT INTO external_evidence VALUES(?,?,?,?,?,?)",(id,project,kind,source,clean,now()))
        self.app.governance.audit("github_read",project,kind+" "+source)
        return {"id":id,"source":source}
    def issue(self,d):
        if d.get("confirm")!="FETCH":raise ValueError("Explicit FETCH required for GitHub reads.")
        project=self.app.project(d.get("project"),False);repo=repository(d.get("owner"),d.get("repo"));num=d.get("number")
        if type(num) is not int or not 1<=num<=2_147_483_647:raise ValueError("Invalid issue number.")
        data=self.fetch(f"/repos/{repo}/issues/{num}")
        title=str(data.get("title") or "")[:300];body=str(data.get("body") or "")[:6000]
        return self.save(project,"issue",repo+"#"+str(num),{"title":title,"body":body,"state":str(data.get("state",""))[:50],"number":num})
    def checks(self,d):
        if d.get("confirm")!="FETCH":raise ValueError("Explicit FETCH required for GitHub reads.")
        project=self.app.project(d.get("project"),False);repo=repository(d.get("owner"),d.get("repo"));sha=d.get("sha")
        if not isinstance(sha,str) or not re.fullmatch(r"[0-9a-fA-F]{40}",sha):raise ValueError("Supply the exact 40-character commit SHA.")
        data=self.fetch(f"/repos/{repo}/commits/{sha}/check-runs?per_page=50")
        rows=data.get("check_runs",[])
        if not isinstance(rows,list):raise ValueError("Unexpected check response.")
        checks=[{k:str(x.get(k,""))[:200] for k in ("name","status","conclusion","head_sha")} for x in rows[:50] if isinstance(x,dict)]
        return self.save(project,"checks",repo+"@"+sha,{"checks":checks,"total":data.get("total_count"),"note":"Remote checks are commit-scoped external evidence, not proof of a Nexus staged snapshot."})
    def list(self,project):
        self.app.project(project,False)
        return [{**r,"data":json.loads(r["data"])} for r in self.db.rows("SELECT * FROM external_evidence WHERE project=? ORDER BY rowid DESC LIMIT 30",(project,))]
