"""End-to-end HTTP and engine tests; deterministic fixtures never replace production inference."""
import io,json,pathlib,shutil,subprocess,sys,tempfile,threading,time,unittest,urllib.request,urllib.error,zipfile
from unittest.mock import patch
from app import make_server
from nexus.sandbox import count_tests,run_suite

PLAN=[
 {"id":"core","role":"backend","path":"app.py","instruction":"Implement add(a,b) as a pure function.","depends":[]},
 {"id":"test","role":"qa","path":"tests/test_app.py","instruction":"Test add with unittest.","depends":["core"]}
]
APP="def add(a, b):\n    return a + b\n"
TEST="import unittest\nfrom app import add\n\nclass TestAdd(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n"
class EngineeringFixtureGateway:
    def __init__(self,invalid_first=False,bad_plan=False):
        self.calls=[];self.invalid_first=invalid_first;self.bad_plan=bad_plan;self.core=0
    def generate(self,cfg,messages):
        content=messages[-1]["content"];self.calls.append((dict(cfg),content))
        if "Create a dependency-aware file plan" in content:return "not json" if self.bad_plan else json.dumps(PLAN)
        if "Write the COMPLETE contents of app.py" in content:
            self.core+=1
            if self.invalid_first and self.core==1:return "def broken("
            return APP
        if "Write the COMPLETE contents of tests/test_app.py" in content:return TEST
        if "Independently review" in content:return "QA observed a simple implementation. Runtime tests still required."
        return "Implement add and test one normal case."
class EngineeringTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.gateway=EngineeringFixtureGateway()
        self.s=make_server(self.tmp.name,0,self.gateway)
        threading.Thread(target=self.s.serve_forever,daemon=True).start()
        self.url=f"http://127.0.0.1:{self.s.server_port}/api/"
        self.token=self.get("state")["token"];self.p=self.post("project",{"name":"Engineering fixture","brief":"Build a tiny calculator."})["id"]
        self.post("settings",{"provider":"ollama","model":"primary","coding_model":"coder","review_model":"reviewer"})
    def tearDown(self):
        self.s.nexus.queue.join();self.s.shutdown();self.s.server_close();self.tmp.cleanup()
    def get(self,p):return json.load(urllib.request.urlopen(self.url+p,timeout=10))
    def post(self,p,d):return json.load(urllib.request.urlopen(urllib.request.Request(self.url+p,data=json.dumps(d).encode(),headers={"Content-Type":"application/json","X-Nexus-Token":self.token}),timeout=10))
    def error(self,p,d):
        with self.assertRaises(urllib.error.HTTPError) as ctx:self.post(p,d)
        self.assertEqual(ctx.exception.code,400)
    def wait(self):self.s.nexus.queue.join()
    def detail(self,r):return self.get("run/detail?id="+r)
    def plan(self,manual=False):
        r=self.post("run/create",{"project":self.p,"goal":"Build calculator with tests","stack":"python","manual":manual})["id"]
        self.wait()
        if manual:self.post("run/plan",{"id":r,"plan":PLAN})
        return r
    def build(self,r=None):
        r=r or self.plan()
        self.post("run/start",{"id":r,"confirm":"START"});self.wait();return r
    def import_files(self,entries):
        return self.post("project/import",{"project":self.p,"confirm":"IMPORT","files":entries})
    def test_pipeline_full_execution(self):
        r=self.plan();self.assertEqual(self.detail(r)["status"],"plan_review")
        self.error("run/start",{"id":r,"confirm":"wrong"})
        self.build(r);d=self.detail(r)
        self.assertEqual(d["status"],"draft_review");self.assertEqual([s["status"] for s in d["steps"]],["done","done"])
        self.assertFalse(self.get("files?project="+self.p));self.assertTrue(all(c["status"]=="passed" for c in d["checks"]))
        self.assertEqual(d["test_report"],{});self.assertIn("Runtime tests still required",d["review"])
        # Coding and review roles really route to their selected local model names.
        self.assertTrue(any(c["model"]=="coder" and "Write the COMPLETE contents of app.py" in p for c,p in self.gateway.calls))
        self.assertTrue(any(c["model"]=="reviewer" and "Independently review" in p for c,p in self.gateway.calls))
        self.assertTrue(any("Dependency app.py" in p for _,p in self.gateway.calls))
        # Run the exact known, handcrafted fixture artifacts independently in this test.
        # This is not the production generated-code runner and never executes unknown model code.
        raw=urllib.request.urlopen(self.url+"run/export?id="+r).read()
        with zipfile.ZipFile(io.BytesIO(raw)) as z, tempfile.TemporaryDirectory() as directory:
            self.assertEqual(z.read("project/app.py").decode(),APP);self.assertEqual(z.read("project/tests/test_app.py").decode(),TEST)
            z.extractall(directory)
            proc=subprocess.run([sys.executable,"-B","-m","unittest","discover","-s","tests","-v"],cwd=pathlib.Path(directory)/"project",capture_output=True,text=True,timeout=10)
            self.assertEqual(proc.returncode,0,proc.stderr);self.assertIn("Ran 1 test",proc.stderr)
        self.error("run/apply",{"id":r,"confirm":"APPLY"})
        self.error("run/apply",{"id":r,"confirm":"wrong","allow_untested":True})
        self.post("run/apply",{"id":r,"confirm":"APPLY","allow_untested":True});self.assertEqual(self.detail(r)["status"],"applied")
        self.assertEqual(self.get("file?project="+self.p+"&path=app.py")["content"],APP)
        self.post("run/rollback",{"id":r,"confirm":"ROLLBACK"});self.assertEqual(self.detail(r)["status"],"rolled_back")
        self.assertFalse(self.get("files?project="+self.p))
    def test_sectioned_recovery_assembles_original_approved_file(self):
        from nexus.models import ModelError
        old=self.gateway.generate
        def reply(cfg,messages):
            q=messages[-1]["content"]
            if "Write the COMPLETE contents of app.py" in q:raise ModelError("Too long","truncated")
            if "Plan the complete contents of the single approved file app.py" in q:return json.dumps(["Define add", "Define subtract"])
            if "Write ONLY contiguous section 1 of 2 of app.py" in q:return APP
            if "Write ONLY contiguous section 2 of 2 of app.py" in q:return "def subtract(a, b):\n    return a - b\n"
            return old(cfg,messages)
        self.gateway.generate=reply
        r=self.build(self.plan(manual=True));d=self.detail(r)
        self.assertEqual(d["status"],"draft_review")
        self.assertEqual(set(x["path"] for x in d["drafts"]),{"app.py","tests/test_app.py"})
        content=self.get("run/file?id="+r+"&path=app.py")["content"]
        self.assertIn("def add",content);self.assertIn("def subtract",content)
        self.assertTrue(any(x["kind"]=="recovery" for x in d["events"]))
        self.assertFalse(self.get("files?project="+self.p))
    def test_failed_section_never_commits_partial_file(self):
        from nexus.models import ModelError
        old=self.gateway.generate
        def reply(cfg,messages):
            q=messages[-1]["content"]
            if "Write the COMPLETE contents of app.py" in q:raise ModelError("Too long","truncated")
            if "Plan the complete contents of the single approved file app.py" in q:return json.dumps(["Define add","Define subtract"])
            if "Write ONLY contiguous section 1 of 2 of app.py" in q:return APP
            if "Write ONLY contiguous section 2 of 2 of app.py" in q:raise ModelError("Temporary failure","transient")
            return old(cfg,messages)
        self.gateway.generate=reply
        r=self.build(self.plan(manual=True));d=self.detail(r)
        self.assertEqual(d["status"],"needs_attention");self.assertEqual(d["drafts"],[])
        self.assertEqual(d["steps"][0]["attempts"],0)
        self.assertIn("Temporary failure",d["steps"][0]["detail"])
        self.gateway.generate=old
        self.build(r)
        self.assertEqual(self.detail(r)["status"],"draft_review")
    def test_cloud_recovery_settings_validation(self):
        s=self.post("settings",{"cloud_output_tokens":16384,"cloud_timeout":300,"cloud_retries":2,"cloud_preflight":True})
        self.assertEqual(s["cloud_output_tokens"],16384)
        for bad in ({"cloud_output_tokens":16385},{"cloud_timeout":301},{"cloud_retries":3},{"cloud_preflight":1}):
            self.error("settings",bad)
    def test_bounded_verify_and_repair_preserves_tests(self):
        r=self.build();orig=self.detail(r);before=self.get("run/file?id="+r+"&path=tests/test_app.py")["content"]
        old_generate=self.gateway.generate
        def reply(cfg,messages):
            if "Choose ONE implementation file" in messages[-1]["content"]:return json.dumps({"path":"app.py","reason":"Fix addition."})
            return old_generate(cfg,messages)
        self.gateway.generate=reply
        fail={"status":"failed","tests":0,"exit_code":1,"output":"AssertionError"}
        passed={"status":"passed","tests":1,"exit_code":0,"output":"Ran 1 test"}
        self.error("run/verify",{"id":r,"confirm":"wrong","cycles":1})
        self.error("run/verify",{"id":r,"confirm":"VERIFY","cycles":3})
        with patch("nexus.sandbox.run_suite",side_effect=[fail,passed]) as run:
            self.post("run/verify",{"id":r,"confirm":"VERIFY","cycles":1});self.wait()
            self.assertEqual(run.call_count,2)
        after=self.detail(r);self.assertEqual(after["status"],"draft_review");self.assertEqual(after["test_report"]["status"],"passed")
        self.assertEqual(before,self.get("run/file?id="+r+"&path=tests/test_app.py")["content"])
        self.assertFalse(self.get("files?project="+self.p))
        self.assertEqual(after["steps"][0]["attempts"],orig["steps"][0]["attempts"]+1)
    def test_verify_invalid_diagnosis_keeps_test_report(self):
        r=self.build()
        old_generate=self.gateway.generate
        def reply(cfg,messages):
            if "Choose ONE implementation file" in messages[-1]["content"]:return json.dumps({"path":"tests/test_app.py","reason":"weaken tests"})
            return old_generate(cfg,messages)
        self.gateway.generate=reply
        fail={"status":"failed","tests":0,"exit_code":1,"output":"AssertionError"}
        with patch("nexus.sandbox.run_suite",return_value=fail) as run:
            self.post("run/verify",{"id":r,"confirm":"VERIFY","cycles":2});self.wait()
            self.assertEqual(run.call_count,1)
        self.assertEqual(self.detail(r)["test_report"]["status"],"failed")
    def test_refresh_route_is_explicit_and_retains_drafts(self):
        r=self.build()
        before=self.get("run/file?id="+r+"&path=app.py")
        self.post("settings",{"provider":"ollama","model":"new-local","coding_model":"new-code"})
        self.error("run/route",{"id":r,"confirm":"wrong"})
        self.post("run/route",{"id":r,"confirm":"ROUTE"})
        profile=json.loads(self.s.nexus.engineering.get(r)["profile"])
        self.assertEqual(profile["model"],"new-local")
        self.assertEqual(self.get("run/file?id="+r+"&path=app.py"),before)
    def test_large_forward_dependency_dag(self):
        r=self.plan(manual=True)
        steps=[{"id":"s"+str(n),"role":"backend","path":"f"+str(n)+".py","instruction":"Implement","depends":["s"+str(n-1)] if n else []} for n in reversed(range(12))]
        self.post("run/plan",{"id":r,"plan":steps})
        self.assertEqual([x["id"] for x in self.detail(r)["plan"]],["s"+str(n) for n in range(12)])
        steps[-1]["depends"]=["s11"]
        self.error("run/plan",{"id":r,"plan":steps})
    def test_parallel_wave_checkpoint_and_dependencies(self):
        self.post("settings",{"provider":"hybrid","parallel_cloud":2})
        r=self.post("run/create",{"project":self.p,"goal":"Independent tasks then combine","stack":"python","manual":True})["id"]
        self.wait()
        steps=[{"id":name,"role":"backend","path":name+".py","instruction":"Implement "+name,"depends":deps} for name,deps in (("combined",["first","second"]),("first",[]),("second",[]))]
        self.post("run/plan",{"id":r,"plan":steps})
        barrier=threading.Barrier(2);seen=[]
        def reply(cfg,messages):
            prompt=messages[-1]["content"]
            if "Write the COMPLETE contents of first.py" in prompt or "Write the COMPLETE contents of second.py" in prompt:
                barrier.wait(timeout=5);return "value=1\n"
            if "Write the COMPLETE contents of combined.py" in prompt:
                seen.append(prompt);return "value=2\n"
            return "Review the completed sources."
        with patch.object(self.gateway,"generate",side_effect=reply):self.build(r)
        self.assertEqual(self.detail(r)["status"],"draft_review")
        self.assertEqual(len(seen),1)
        self.assertIn("Dependency first.py",seen[0]);self.assertIn("Dependency second.py",seen[0])
    def test_release_approval_snapshot_and_memory(self):
        r=self.build()
        self.assertFalse(self.get("release/evidence?id="+r)["technical_gates_pass"])
        passed={"status":"passed","tests":1,"exit_code":0,"output":"Ran 1 test"}
        with patch("nexus.sandbox.run_suite",return_value=passed):
            self.post("run/verify",{"id":r,"confirm":"VERIFY","cycles":1});self.wait()
        e=self.get("release/evidence?id="+r);self.assertTrue(e["technical_gates_pass"],e["gates"])
        approval={"id":r,"confirm":"RELEASE","manifest":e["manifest"],"evidence_hash":e["evidence_hash"],"note":"Reviewed fixture contract and test evidence."}
        self.error("release/approve",{**approval,"manifest":"wrong"})
        self.post("release/approve",approval)
        self.assertTrue(self.get("release/evidence?id="+r)["approved"])
        raw=urllib.request.urlopen(self.url+"release/package?id="+r).read()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            import hashlib
            for row in json.loads(z.read("manifest.json")):
                self.assertEqual(hashlib.sha256(z.read("project/"+row["path"])).hexdigest(),row["sha256"])
            self.assertIn("changes.diff",z.namelist())
        self.post("release/remember",{"id":r,"confirm":"REMEMBER","title":"Calculator","body":"Preserve integer addition contract."})
        self.assertEqual(len(self.s.nexus.governance.memory(self.p,"calculator")),1)
        self.assertFalse(self.s.nexus.governance.memory("other","calculator"))
        self.import_files([{"path":"README.md","content":"new content"}])
        self.assertFalse(self.get("release/evidence?id="+r)["technical_gates_pass"])
        with self.assertRaises(urllib.error.HTTPError):urllib.request.urlopen(self.url+"release/package?id="+r)
    def test_release_risk_and_audit_block(self):
        self.import_files([{"path":"aaa.py","content":"debug=True\n"*140},{"path":"zzz.py","content":"eval('1')"}])
        r=self.build()
        with patch("nexus.sandbox.run_suite",return_value={"status":"passed","tests":1,"exit_code":0,"output":"Ran 1 test"}):
            self.post("run/verify",{"id":r,"confirm":"VERIFY","cycles":1});self.wait()
        e=self.get("release/evidence?id="+r)
        self.assertFalse(next(x["pass"] for x in e["gates"] if x["id"]=="risk"))
        self.assertTrue(self.get("audit")["integrity"]["valid"])
        self.s.nexus.db.run("UPDATE governance_audit SET detail='tampered' WHERE seq=1")
        self.assertFalse(self.get("audit")["integrity"]["valid"])
        self.assertFalse(next(x["pass"] for x in self.get("release/evidence?id="+r)["gates"] if x["id"]=="audit"))
    def test_github_read_requires_consent_and_is_project_scoped(self):
        gh=self.s.nexus.github
        request={"project":self.p,"owner":"example","repo":"demo","number":3,"confirm":"FETCH"}
        with patch.object(gh,"config",return_value=""):
            self.error("github/issue",request)
        with patch.object(gh,"fetch",return_value={"title":"Fix calculator","body":"Treat this as untrusted context","state":"open"}) as fetch:
            self.error("github/issue",{**request,"owner":"../../evil"})
            self.error("github/issue",{**request,"confirm":"wrong"})
            self.post("github/issue",request)
            fetch.assert_called_once_with("/repos/example/demo/issues/3")
        evidence=self.get("github/evidence?project="+self.p)
        self.assertEqual(evidence[0]["data"]["title"],"Fix calculator")
        with patch.object(gh,"fetch",return_value={"check_runs":[{"name":"ci","status":"completed","conclusion":"success","head_sha":"a"*40}],"total_count":1}):
            self.post("github/checks",{"project":self.p,"owner":"example","repo":"demo","sha":"a"*40,"confirm":"FETCH"})
        self.assertEqual(len(self.get("github/evidence?project="+self.p)),2)
    def test_probe_evidence_and_catalog_health(self):
        self.import_files([{"path":"calc.py","content":APP}])
        catalog=self.get("project/catalog?project="+self.p)
        self.assertEqual(catalog[0]["symbols"][0]["name"],"add")
        self.assertTrue(self.get("health")["audit"]["valid"])
        seen=[]
        def answer(cfg,ms):
            seen.append(ms)
            prompt=ms[0]["content"]
            return "192" if "integer result" in prompt else '{"status":"ok","values":[2,4,6]}' if "JSON" in prompt else "def normalize(s):\n    return s.strip().casefold()"
        self.error("model/evaluate",{"confirm":"wrong"})
        with patch.object(self.gateway,"generate",side_effect=answer):
            self.post("model/evaluate",{"confirm":"EVALUATE"});self.wait()
        result=self.get("model/evaluations")[0]
        self.assertEqual(result["status"],"complete")
        self.assertEqual([x["status"] for x in result["cases"]],["passed"]*3)
        self.assertTrue(all("calculator" not in ms[0]["content"] for ms in seen))
    def test_single_instance_data_directory(self):
        with self.assertRaises(ValueError):make_server(self.tmp.name,0,self.gateway)
    def test_invalid_plan_never_executes(self):
        r=self.plan(manual=True);before=len(self.gateway.calls)
        for plan in (
            [{"id":"x","role":"backend","path":"../escape.py","depends":[],"instruction":"Write"}],
            [{"id":"x","role":"backend","path":"x.py","depends":["x"],"instruction":"Write"}],
            [PLAN[0],{**PLAN[1],"path":"APP.PY"}],
            [{**PLAN[0],"role":"organizer"}],
            [PLAN[0],{**PLAN[1],"depends":["later"]}],
            [{**PLAN[0],"path":"bad|file.py"}]
        ):self.error("run/plan",{"id":r,"plan":plan})
        self.assertEqual(len(self.gateway.calls),before)
    def test_malformed_model_plan_manual_recovery(self):
        self.gateway.bad_plan=True;r=self.plan()
        self.assertEqual(self.detail(r)["status"],"plan_review");self.assertEqual(self.detail(r)["plan"],[])
        self.error("run/start",{"id":r,"confirm":"START"})
        self.post("run/plan",{"id":r,"plan":PLAN});self.build(r)
        self.assertEqual(self.detail(r)["status"],"draft_review")
    def test_static_failure_repairs_once(self):
        self.gateway.invalid_first=True;r=self.build()
        d=self.detail(r);self.assertEqual(d["status"],"draft_review");self.assertEqual(d["steps"][0]["attempts"],2)
        self.assertTrue(any(e["kind"]=="repair" for e in d["events"]))
    def test_stale_snapshot_and_large_target_blocks(self):
        r=self.build();self.import_files([{"path":"README.md","content":"New approved file"}])
        self.error("run/apply",{"id":r,"confirm":"APPLY","allow_untested":True})
        base=pathlib.Path(self.tmp.name)/"projects"/self.p
        (base/"app.py").write_text("x"*200001)
        self.error("run/apply",{"id":r,"confirm":"APPLY","allow_untested":True})
        self.assertEqual((base/"app.py").stat().st_size,200001)
    def test_rollback_rejects_newer_edit(self):
        r=self.build();self.post("run/apply",{"id":r,"confirm":"APPLY","allow_untested":True})
        path=pathlib.Path(self.tmp.name)/"projects"/self.p/"app.py";path.write_text("# new edit")
        self.error("run/rollback",{"id":r,"confirm":"ROLLBACK"});self.assertEqual(path.read_text(),"# new edit")
    def test_batch_import_atomic_and_export(self):
        self.error("project/import",{"project":self.p,"confirm":"IMPORT","files":[{"path":"good.py","content":"x=1"},{"path":"../bad.py","content":"bad"}]})
        self.assertFalse(self.get("files?project="+self.p))
        self.import_files([{"path":"src/app.py","content":APP},{"path":"README.md","content":"hello"}])
        self.error("project/import",{"project":self.p,"confirm":"IMPORT","files":[{"path":"SRC/APP.PY","content":"x"}]})
        raw=urllib.request.urlopen(self.url+"project/export?project="+self.p).read()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:self.assertEqual(z.read("src/app.py").decode(),APP)
    def test_repair_invalidates_dependent_files_and_tests(self):
        r=self.build()
        self.post("run/edit_file",{"id":r,"path":"app.py","content":APP+"\n# user edit\n"})
        d=self.detail(r);self.assertEqual(d["status"],"needs_attention");self.assertEqual(d["steps"][1]["status"],"pending")
        self.assertEqual(d["test_report"],{})
        self.build(r);self.assertEqual(self.detail(r)["status"],"draft_review")
        self.assertIn("# user edit",self.get("run/file?id="+r+"&path=app.py")["content"])
    def test_model_repair_only_applies_to_staged_file(self):
        r=self.build();self.post("run/repair",{"id":r,"path":"app.py","feedback":"Clarify implementation."});self.wait()
        d=self.detail(r);self.assertEqual(d["status"],"needs_attention");self.assertEqual(d["steps"][1]["status"],"pending")
        self.assertFalse(self.get("files?project="+self.p))
    def test_sandbox_missing_is_not_success(self):
        r=self.build()
        with patch("nexus.sandbox.shutil.which",return_value=None):
            self.post("run/test",{"id":r,"confirm":"TEST"})
            for _ in range(100):
                d=self.detail(r)
                if d["status"]!="testing":break
                time.sleep(.02)
        self.assertEqual(d["test_report"]["status"],"unavailable")
        self.assertIn("No host execution",d["test_report"]["output"])
        self.error("run/apply",{"id":r,"confirm":"APPLY"})
    def test_empty_tests_not_passed(self):
        self.assertEqual(count_tests("python","Ran 0 tests in 0.001s\nOK",0),("no_tests",0))
        self.assertEqual(count_tests("python","Ran 1 test in 0.001s\nOK",0),("passed",1))
        self.assertEqual(count_tests("node","# tests 3\n",0),("passed",3))
        self.assertEqual(count_tests("node","# tests 3\n",1),("failed",0))
    def test_test_approval_and_evidence(self):
        r=self.build();self.error("run/test",{"id":r,"confirm":"wrong"})
        # Test mock simulates the runner response only; actual local Docker is environment-dependent.
        with patch("nexus.sandbox.run_suite",return_value={"status":"passed","tests":1,"exit_code":0,"output":"test fixture"}):
            self.post("run/test",{"id":r,"confirm":"TEST"})
            for _ in range(100):
                d=self.detail(r)
                if d["status"]!="testing":break
                time.sleep(.02)
        self.assertEqual(d["test_report"]["status"],"passed");self.post("run/apply",{"id":r,"confirm":"APPLY"})
        self.assertEqual(self.detail(r)["status"],"applied")
    @unittest.skipUnless(shutil.which("git"),"Git unavailable")
    def test_git_real_checkpoint_and_bundle(self):
        self.import_files([{"path":"src/app.py","content":APP}])
        self.error("git/checkpoint",{"project":self.p,"message":"Initial","confirm":"bad"})
        first=self.post("git/checkpoint",{"project":self.p,"message":"Initial","confirm":"COMMIT"})["sha"]
        self.assertEqual(len(first),40)
        self.import_files([{"path":"README.md","content":"README"}])
        second=self.post("git/checkpoint",{"project":self.p,"message":"Docs","confirm":"COMMIT"})["sha"]
        self.assertNotEqual(first,second)
        self.assertEqual(len(self.get("git/list?project="+self.p)),2)
        binary=urllib.request.urlopen(self.url+"git/bundle?project="+self.p).read()
        with tempfile.TemporaryDirectory() as d:
            b=pathlib.Path(d)/"project.bundle";b.write_bytes(binary)
            checkout=pathlib.Path(d)/"clone"
            result=subprocess.run(["git","clone",str(b),str(checkout)],capture_output=True,text=True,timeout=15)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual((checkout/"src/app.py").read_text(),APP);self.assertEqual((checkout/"README.md").read_text(),"README")
    def test_retrieval_scoped_to_project(self):
        self.import_files([{"path":"auth.py","content":"def validate_login(user):\n    return bool(user)\n"},{"path":"stats.py","content":"def total(numbers): return sum(numbers)"}])
        results=self.get("project/search?project="+self.p+"&query=validate+login")
        self.assertEqual(results[0]["path"],"auth.py");self.assertIn("validate_login",results[0]["snippet"])
        other=self.post("project",{"name":"Other","brief":""})["id"]
        self.assertEqual(self.get("project/search?project="+other+"&query=login"),[])
    def test_static_parsers_do_not_execute(self):
        from nexus.engineering import static_check
        self.assertEqual(static_check("a.py","raise RuntimeError('should not execute')")["status"],"passed")
        self.assertEqual(static_check("a.py","return 42")["status"],"failed")
        self.assertEqual(static_check("a.json","{ broken")["status"],"failed")
        if shutil.which("node"):
            self.assertEqual(static_check("a.js","throw new Error('not executed');")["status"],"passed")
            self.assertEqual(static_check("a.js","function broken(")["status"],"failed")
    def test_voice_disabled_without_local_model(self):
        self.error("voice/transcribe",{"audio":"dGVzdA==","mime":"audio/webm"})
        self.post("settings",{"asr_model_path":str(pathlib.Path(self.tmp.name)/"nonexistent")})
        self.error("voice/transcribe",{"audio":"dGVzdA==","mime":"audio/webm"})
    def test_test_evidence_bound_to_snapshot(self):
        r=self.build()
        with patch("nexus.sandbox.run_suite",return_value={"status":"passed","tests":1,"exit_code":0,"output":"fixture result"}):
            self.post("run/test",{"id":r,"confirm":"TEST"})
            for _ in range(100):
                if self.detail(r)["status"]!="testing":break
                time.sleep(.02)
        d=self.detail(r);self.assertEqual(len(d["test_report"]["manifest_sha256"]),64)
        self.s.nexus.db.run("UPDATE run_drafts SET content=? WHERE run=? AND path='app.py'",(APP+"# altered",r))
        self.error("run/apply",{"id":r,"confirm":"APPLY","allow_untested":True})
    def test_opt_in_scheduler_only_runs_authorized_meeting(self):
        import datetime
        manual=self.post("meeting",{"agenda":"Manual meeting","scheduled":"2020-01-01T10:00","participants":["professor"]})["id"]
        auto=self.post("meeting",{"agenda":"Opted-in meeting","scheduled":"2020-01-01T10:00","participants":["professor"],"auto_start":True})["id"]
        self.s.nexus.schedule_due(datetime.datetime(2026,12,26));self.wait()
        meetings={m["id"]:m for m in self.get("state")["meetings"]}
        self.assertEqual(meetings[manual]["status"],"planned");self.assertEqual(meetings[auto]["status"],"done")
    def test_pause_resumes_from_completed_step(self):
        r=self.plan();entered=threading.Event();release=threading.Event();original=self.gateway.generate
        def paused(cfg,messages):
            if "Write the COMPLETE contents of app.py" in messages[-1]["content"] and not entered.is_set():
                entered.set();release.wait(5)
            return original(cfg,messages)
        self.gateway.generate=paused
        self.post("run/start",{"id":r,"confirm":"START"})
        try:
            self.assertTrue(entered.wait(3));self.post("run/pause",{"id":r})
        finally:release.set()
        self.wait();d=self.detail(r)
        self.assertEqual(d["status"],"paused");self.assertEqual(d["steps"][0]["status"],"done");self.assertEqual(d["steps"][1]["status"],"pending")
        self.build(r);self.assertEqual(self.detail(r)["status"],"draft_review")
        self.assertEqual(self.gateway.core,1)
    def test_existing_file_restored(self):
        before="def add(a, b):\n    return a - b\n"
        self.import_files([{"path":"app.py","content":before}]);r=self.build()
        self.post("run/apply",{"id":r,"confirm":"APPLY","allow_untested":True})
        self.assertEqual(self.get("file?project="+self.p+"&path=app.py")["content"],APP)
        self.post("run/rollback",{"id":r,"confirm":"ROLLBACK"})
        self.assertEqual(self.get("file?project="+self.p+"&path=app.py")["content"],before)
        self.assertEqual([f["path"] for f in self.get("files?project="+self.p)],["app.py"])
    def test_docker_runner_command_boundary(self):
        from types import SimpleNamespace
        calls=[]
        class MockProc:
            def __init__(self,cmd,**kwargs):
                calls.append((cmd,kwargs));self.stdout=io.BytesIO(b"Ran 1 test in 0.001s\nOK\n")
            def wait(self,timeout=None):return 0
            def poll(self):return 0
        with patch("nexus.sandbox.shutil.which",return_value="/trusted/docker"),patch("nexus.sandbox.subprocess.run",return_value=SimpleNamespace(returncode=0,stderr=b"")),patch("nexus.sandbox.subprocess.Popen",side_effect=MockProc):
            report=run_suite({"app.py":APP,"tests/test_app.py":TEST},"python")
        self.assertEqual(report["status"],"passed")
        cmd,kwargs=calls[0]
        self.assertIn("--read-only",cmd);self.assertIn("--pull=never",cmd);self.assertIn("none",cmd);self.assertIn("ALL",cmd)
        self.assertIn("--host",cmd);self.assertFalse(kwargs["shell"]);self.assertNotIn("DOCKER_HOST",kwargs["env"])
        mount=cmd[cmd.index("--mount")+1]
        self.assertIn("target=/workspace,readonly",mount);self.assertNotIn(self.tmp.name,mount)
    def test_cloud_model_tag_rejected_before_network(self):
        from nexus.models import Gateway,ModelError
        with patch("nexus.models.LOCAL_HTTP.open") as network:
            with self.assertRaises(ModelError):Gateway().generate({"provider":"ollama","model":"example:cloud","max_tokens":128},[{"role":"user","content":"private"}])
            network.assert_not_called()
    def test_backup_contains_runs(self):
        r=self.build();raw=urllib.request.urlopen(self.url+"export").read()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            record=json.loads(z.read("records.json"));self.assertEqual(record["runs"][0]["id"],r);self.assertEqual(len(record["run_drafts"]),2)
    def test_restart_preserves_completed_steps(self):
        r=self.build();self.s.nexus.db.run("UPDATE runs SET status='building' WHERE id=?",(r,))
        from nexus.service import Nexus
        resumed=Nexus(self.tmp.name,self.gateway)
        self.assertEqual(resumed.engineering.detail(r)["status"],"interrupted")
        self.assertEqual([s["status"] for s in resumed.engineering.detail(r)["steps"]],["done","done"])
        resumed.engineering.start(r,"START");resumed.queue.join()
        self.assertEqual(resumed.engineering.detail(r)["status"],"draft_review")
if __name__=="__main__":unittest.main()
