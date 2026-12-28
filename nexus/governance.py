"""Local governance: immutable-by-API approval records, hash-linked audit, release artifacts.
Not an externally anchored signature or multi-tenant identity service.
"""
import hashlib,json,zipfile,io,difflib
from .store import now,uid
from .quality import scan
from .engineering import fingerprint,static_check

def canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode("utf-8")
def digest(value):return hashlib.sha256(canonical(value)).hexdigest()

class Governance:
    def __init__(self,app):
        self.app=app;self.db=app.db
        with self.db.conn() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS governance_audit(
                seq INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL, action TEXT NOT NULL,
                subject TEXT NOT NULL, detail TEXT NOT NULL, previous TEXT NOT NULL, hash TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS release_approvals(
                id TEXT PRIMARY KEY, run TEXT NOT NULL, manifest TEXT NOT NULL, evidence_hash TEXT NOT NULL,
                reviewer TEXT NOT NULL, note TEXT NOT NULL, created TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS release_memory(
                id TEXT PRIMARY KEY, project TEXT NOT NULL, run TEXT NOT NULL, manifest TEXT NOT NULL,
                title TEXT NOT NULL, body TEXT NOT NULL, created TEXT NOT NULL);
            """)
    def audit(self,action,subject,detail):
        event={"created":now(),"action":str(action)[:80],"subject":str(subject)[:120],"detail":str(detail)[:1000]}
        with self.db.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT seq,hash FROM governance_audit ORDER BY seq DESC LIMIT 1").fetchone()
            prev=row["hash"] if row else "0"*64
            h=digest({**event,"previous":prev})
            c.execute("INSERT INTO governance_audit(seq,created,action,subject,detail,previous,hash) VALUES(?,?,?,?,?,?,?)",((row["seq"]+1 if row else 1),*event.values(),prev,h))
        return h
    def integrity(self):
        prev="0"*64
        rows=self.db.rows("SELECT * FROM governance_audit ORDER BY seq")
        for expected,r in enumerate(rows,1):
            body={k:r[k] for k in ("created","action","subject","detail","previous")}
            if r["seq"]!=expected or r["previous"]!=prev or digest(body)!=r["hash"]:
                return {"valid":False,"count":len(rows),"head":prev,"first_invalid":r["seq"]}
            prev=r["hash"]
        return {"valid":True,"count":len(rows),"head":prev}
    def recent(self):
        return {"integrity":self.integrity(),"events":self.db.rows("SELECT * FROM governance_audit ORDER BY seq DESC LIMIT 50")}
    def evidence(self,id):
        eng=self.app.engineering;r=eng.get(id);files=eng.overlay(id);manifest=fingerprint(files)
        steps=self.db.rows("SELECT step,status,path FROM run_steps WHERE run=? ORDER BY position",(id,))
        report=json.loads(r["test_report"])
        checks=[static_check(p,c) for p,c in eng.drafts(id).items()]
        findings=scan(files)
        matched=report.get("manifest_sha256")==manifest
        runtime_ok=matched and report.get("status")=="passed" and type(report.get("tests")) is int and report["tests"]>0 and report.get("exit_code")==0
        try:
            expected=files if r["status"]=="applied" else eng.base(id)
            current_ok=eng.snapshot(r["project"])==expected
        except (ValueError,OSError):current_ok=False
        # Generated tests alone cannot establish independent product correctness. Human explicitly attests review.
        gates=[
          {"id":"draft","label":"Complete approved plan","pass":bool(r["approved"] and steps and all(x["status"]=="done" for x in steps) and r["review"] and r["status"] in {"draft_review","applied"})},
          {"id":"current","label":"Project matches reviewed baseline or applied snapshot","pass":current_ok},
          {"id":"static","label":"No parser errors in staged files","pass":bool(checks) and not any(x["status"]=="failed" for x in checks)},
          {"id":"tests","label":"Nonempty passing isolated suite for exact snapshot","pass":runtime_ok},
          {"id":"risk","label":"No matching high/critical source heuristics","pass":not any(x["severity"] in {"high","critical"} for x in findings)},
          {"id":"audit","label":"Local hash-linked audit history valid","pass":self.integrity()["valid"]},
        ]
        # Approval is bound to exact snapshot and evidence fingerprint, not just a run ID.
        body={"run":id,"manifest":manifest,"steps":steps,"checks":checks,"runtime":report,
              "requirements":r["requirements"],"review":r["review"],"findings":findings,"gates":gates}
        evidence_hash=digest(body)
        approval=self.db.one("SELECT * FROM release_approvals WHERE run=? AND manifest=? AND evidence_hash=? ORDER BY rowid DESC LIMIT 1",(id,manifest,evidence_hash))
        return {**body,"evidence_hash":evidence_hash,"technical_gates_pass":all(g["pass"] for g in gates),
                "approved":bool(approval),"approval":approval,"disclaimer":"Local gate only; does not certify security, visual quality, functional correctness, deployment, or independent review."}
    def approve(self,id,confirm,manifest,evidence_hash,note):
        if confirm!="RELEASE":raise ValueError("Type RELEASE to approve this exact evidence and artifact.")
        if not isinstance(note,str) or not 10<=len(note.strip())<=2000:raise ValueError("Enter a review note (10–2000 characters).")
        with self.app.write_lock:
            e=self.evidence(id)
            if manifest!=e["manifest"] or evidence_hash!=e["evidence_hash"]:raise ValueError("Release evidence changed. Refresh before approval.")
            if not e["technical_gates_pass"]:raise ValueError("All technical release gates must pass before approval.")
            reviewer=self.db.settings()["name"];a=uid()
            self.db.run("INSERT INTO release_approvals VALUES(?,?,?,?,?,?,?)",(a,id,manifest,evidence_hash,reviewer,note.strip(),now()))
            self.audit("release_approved",id,"Snapshot "+manifest+" · evidence "+evidence_hash)
            return {"approval":a}
    def package(self,id):
        with self.app.write_lock:
            e=self.evidence(id)
            if not e["technical_gates_pass"] or not e["approved"]:raise ValueError("Approve current passing release evidence first.")
            run=self.app.engineering.get(id)
            # If source changed since snapshot or approved application, release is stale.
            current=self.app.engineering.snapshot(run["project"])
            expected=self.app.engineering.overlay(id) if run["status"]=="applied" else self.app.engineering.base(id)
            if current!=expected:raise ValueError("Project changed after review. New release evidence required.")
            files=self.app.engineering.overlay(id)
            manifest=[{"path":p,"sha256":hashlib.sha256(c.encode("utf-8")).hexdigest(),"bytes":len(c.encode("utf-8"))} for p,c in sorted(files.items())]
            out=io.BytesIO()
            with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
                for p,c in sorted(files.items()):z.writestr("project/"+p,c)
                z.writestr("release-evidence.json",json.dumps(e,ensure_ascii=False,indent=2))
                z.writestr("manifest.json",json.dumps(manifest,ensure_ascii=False,indent=2))
                base=self.app.engineering.base(id)
                diff=[]
                for p in sorted(set(base)|set(files)):
                    if base.get(p)==files.get(p):continue
                    diff.extend(difflib.unified_diff(base.get(p,"").splitlines(keepends=True),files.get(p,"").splitlines(keepends=True),
                        fromfile="a/"+p if p in base else "/dev/null",tofile="b/"+p if p in files else "/dev/null"))
                z.writestr("changes.diff","".join(diff))
                z.writestr("REVIEW.md","Local release gate accepted. Review release-evidence.json and manifest.json. No deployment is performed. Additional security, integration and operational controls may be required.")
            self.audit("release_exported",id,"Snapshot "+e["manifest"])
            return out.getvalue()
    def remember(self,id,confirm,title,body):
        if confirm!="REMEMBER":raise ValueError("Explicit REMEMBER required.")
        if not isinstance(title,str) or not 1<=len(title.strip())<=120 or not isinstance(body,str) or not 1<=len(body.strip())<=3000:raise ValueError("Provide a short title and reviewed lesson.")
        with self.app.write_lock:
            e=self.evidence(id)
            if not e["approved"] or not e["technical_gates_pass"]:raise ValueError("Lessons must reference approved passing release evidence.")
            r=self.app.engineering.get(id);mid=uid()
            self.db.run("INSERT INTO release_memory VALUES(?,?,?,?,?,?,?)",(mid,r["project"],id,e["manifest"],title.strip(),body.strip(),now()))
            self.audit("lesson_saved",id,"Reviewed project lesson "+mid)
            return {"id":mid}
    def memory(self,project,query):
        from .retrieval import tokens
        if not project:return []
        words=tokens(query);rows=self.db.rows("SELECT title,body,run,manifest,created FROM release_memory WHERE project=? ORDER BY created DESC LIMIT 120",(project,))
        return sorted(rows,key=lambda r:len(words & tokens(r["title"]+" "+r["body"])),reverse=True)[:4]
