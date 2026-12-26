"""Measured synthetic probes through the actual configured model router.
No user files are transmitted or generated code executed by these probes.
"""
import ast,json,time,re
from .store import uid,now
from .engineering import json_value,strip_fence

CASES=(
 ("arithmetic","Return only the integer result of (17 * 13) - 29.",lambda s:s.strip()=="192"),
 ("schema","Return only JSON object with keys status and values. status must be 'ok', values must be [2,4,6].",lambda s:json_value(s)=={"status":"ok","values":[2,4,6]}),
 ("source_contract","Output only a Python function named normalize with exactly one positional argument. It should return its input stripped and casefolded.",None),
)
def valid_source(response):
    tree=ast.parse(strip_fence(response))
    # Check structural contract only, not semantic correctness. Never execute model output.
    return len(tree.body)==1 and isinstance(tree.body[0],ast.FunctionDef) and tree.body[0].name=="normalize" and len(tree.body[0].args.args)==1
class Evaluation:
    def __init__(self,app):
        self.app=app;self.db=app.db
        self.db.run("""CREATE TABLE IF NOT EXISTS model_evaluations(
            id TEXT PRIMARY KEY, provider TEXT NOT NULL, status TEXT NOT NULL, cases TEXT NOT NULL, created TEXT NOT NULL)""")
        self.db.run("UPDATE model_evaluations SET status='interrupted' WHERE status='running'")
    def list(self):
        return [{**r,"cases":json.loads(r["cases"])} for r in self.db.rows("SELECT * FROM model_evaluations ORDER BY rowid DESC LIMIT 30")]
    def start(self,d):
        if d.get("confirm")!="EVALUATE":raise ValueError("Type EVALUATE: this uses up to three model calls (fallback may add attempts).")
        cfg=self.db.settings()
        from .providers import ORDER
        selected=d.get("provider","")
        if selected and (selected not in ORDER or cfg["provider"]!="hybrid"):raise ValueError("Select Hybrid and a valid provider for isolated provider evaluation.")
        if selected:cfg={**cfg,"probe_provider":selected}
        # Evaluations do not use personal/project memory or source.
        cfg={**cfg,"role":"evaluation","max_tokens":min(cfg.get("max_tokens",768),768)}
        id=uid();self.db.run("INSERT INTO model_evaluations VALUES(?,?,?,'[]',?)",(id,selected or cfg["provider"],"running",now()))
        def execute():
            rows=[]
            for name,prompt,check in CASES:
                start=time.monotonic();route=None
                try:
                    result=self.app.gateway.generate(cfg,[{"role":"user","content":prompt}])
                    route=getattr(self.app.gateway,"last_route",None)
                    try:ok=bool((check or valid_source)(result));status="passed" if ok else "failed"
                    except (ValueError,SyntaxError,TypeError,RecursionError):status="failed"
                except Exception:status="unavailable"
                rows.append({"case":name,"status":status,"latency_ms":round((time.monotonic()-start)*1000),"route":route})
                self.db.run("UPDATE model_evaluations SET cases=? WHERE id=?",(json.dumps(rows),id))
            self.db.run("UPDATE model_evaluations SET status='complete' WHERE id=?",(id,))
            self.app.governance.audit("evaluation_complete",id,"Synthetic evaluation completed; no generated code executed.")
            return "Model evaluation "+str(sum(x["status"]=="passed" for x in rows))+"/3 passed"
        try:return {"id":id,**self.app.enqueue("Model evaluation",execute,lambda:self.db.run("UPDATE model_evaluations SET status='interrupted' WHERE id=?",(id,)),scope=("evaluation",),config=cfg)}
        except Exception:self.db.run("UPDATE model_evaluations SET status='interrupted' WHERE id=?",(id,));raise
