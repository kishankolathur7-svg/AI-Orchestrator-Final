import concurrent.futures, tempfile, pathlib, threading, time, unittest, json, os
from unittest.mock import patch
try:
    from cryptography.fernet import Fernet
    from fastapi.testclient import TestClient
    from server import Config, create_app
    from nexus.accounts import Accounts,QuotaError,DEFAULT_LIMITS
    from nexus.hosted_gateway import HostedGateway,InferenceGate,RouteHealth
    from nexus.providers import Provider,ProviderError
    from nexus.store import Store
    from nexus.models import ModelError
    from nexus.job_scheduler import JobScheduler
    HOSTED=True
except ImportError:HOSTED=False

@unittest.skipUnless(HOSTED,"Install hosted dependencies")
class AdminControls(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=pathlib.Path(self.tmp.name);self.key=Fernet.generate_key().decode()
        self.accounts=Accounts(self.root,"",self.key)
        self.admin=self.accounts.create("owner","owner-password-good",admin=True)
        self.user=self.accounts.create("guest","guest-password-good")
        self.other=self.accounts.create("other","other-password-good")
    def test_roles_migration_persistence_and_no_auto_elevation(self):
        self.assertEqual(self.accounts.control(self.user)["role"],"user")
        self.accounts.promote("guest")
        again=Accounts(self.root,"",self.key)
        self.assertEqual(again.control(self.user)["role"],"admin")
        self.assertIsNone(again.summary(self.user)["limits"]["inference"])
    def test_password_change_revokes_old_sessions(self):
        token=self.accounts.login("guest","guest-password-good")
        self.assertIsNotNone(self.accounts.session(token))
        self.accounts.change_password(self.user,"guest-password-good","replacement-password-good")
        self.assertIsNone(self.accounts.session(token))
        self.assertIsNone(self.accounts.login("guest","guest-password-good"))
        self.assertIsNotNone(self.accounts.login("guest","replacement-password-good"))
    def test_existing_account_migration_preserves_old_id_and_keys(self):
        self.accounts.save_provider(self.user,"groq",{"key":"fixture-secret-123","model":"test","enabled":True,"daily_limit":0})
        self.accounts.db.run("DELETE FROM account_controls WHERE account_id=?",(self.user,))
        again=Accounts(self.root,"",self.key)
        self.assertEqual(again.control(self.user)["role"],"user")
        self.assertEqual(again.credentials(self.user)["GROQ_API_KEY"],"fixture-secret-123")
    def test_atomic_user_action_quota(self):
        self.accounts.update_user(self.admin,self.user,{"limits":{"project":3}})
        def reserve(_):
            try:self.accounts.charge_action(self.user,"project");return 1
            except QuotaError:return 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:self.assertEqual(sum(pool.map(reserve,range(16))),3)
        self.assertEqual(self.accounts.summary(self.user)["used"]["project"],3)
        for _ in range(7):self.accounts.charge_action(self.admin,"project")
        self.assertEqual(self.accounts.summary(self.admin)["used"]["project"],7)
    def test_admin_api_permissions_and_suspension(self):
        cfg=Config(self.root,"",self.key,"http://testserver",True)
        with TestClient(create_app(cfg),base_url=cfg.origin) as c:
            def login(name):
                r=c.post("/auth/login",json={"username":name,"password":name+"-password-good"},headers={"Origin":cfg.origin});self.assertEqual(r.status_code,200,r.text)
                return c.get("/api/account").json()["token"]
            token=login("guest");self.assertEqual(c.get("/admin").status_code,403);self.assertEqual(c.get("/api/admin").status_code,403)
            self.assertEqual(c.post("/api/admin/user",json={"id":self.user,"patch":{"limits":{"inference":1000}}},headers={"Origin":cfg.origin,"X-Nexus-Token":token}).status_code,403)
            self.assertEqual(c.post("/api/account",json={"role":"admin"},headers={"Origin":cfg.origin,"X-Nexus-Token":token}).status_code,400)
            token=login("owner");self.assertEqual(c.get("/admin").status_code,200);self.assertEqual(c.get("/api/admin").status_code,200)
            self.assertEqual(c.post("/api/admin/user",json={"id":self.user,"patch":{"limits":{"project":1}}},headers={"Origin":cfg.origin,"X-Nexus-Token":token}).status_code,200)
            token=login("guest");headers={"Origin":cfg.origin,"X-Nexus-Token":token}
            self.assertEqual(c.post("/api/settings",json={"cloud_daily_limit":0},headers=headers).status_code,200)
            self.assertEqual(c.post("/api/project",json={"name":"first"},headers=headers).status_code,200)
            self.assertEqual(c.post("/api/project",json={"name":"second"},headers=headers).status_code,429)
            self.accounts.update_user(self.admin,self.user,{"suspended":True})
            self.assertEqual(c.get("/api/state").status_code,401)
            self.assertIsNone(self.accounts.login("guest","guest-password-good"))
    def shared_setup(self):
        self.accounts.update_policy(self.admin,{"shared_enabled":True,"shared_total":1})
        self.accounts.save_shared(self.admin,"groq",{"key":"shared-fixture-key-01","model":"fixture-model","enabled":True,"daily_limit":0})
        self.accounts.save_provider(self.user,"groq",{"key":"own-fixture-key-01","model":"fixture-model","enabled":True,"daily_limit":0})
        self.accounts.shared_optin(self.user,True)
        self.accounts.shared_optin(self.other,True)
        self.accounts.shared_optin(self.admin,True)
    def test_shared_global_atomic_and_admin_exempt(self):
        self.shared_setup()
        p=Provider.load("groq",self.accounts.shared_credentials())
        def reserve(id):
            try:return self.accounts.reserve_inference(id,"shared",p)
            except ProviderError:return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(reserve,[self.user,self.other]))
        self.assertEqual(sum(r is not None for r in results),1)
        self.assertIsNotNone(reserve(self.admin))
        self.assertEqual(self.accounts.admin_state(self.admin)["shared_used"],1)
    def test_shared_then_own_fallback_and_redaction(self):
        self.shared_setup();db=Store(self.root/"workspace");db.update_settings({"provider":"hybrid","cloud_consent":True,"parallel_cloud":2,"cloud_daily_limit":0,"provider_order":"groq","cloud_timeout":45})
        class Throttle:
            def accept(self,*args):return True
        g=HostedGateway(db,self.accounts,self.user,InferenceGate(),Throttle(),RouteHealth())
        seen=[]
        def fake(p,messages,limit,opener,timeout):
            seen.append(p.key);self.assertNotIn("shared-fixture-key-01",str(messages));self.assertNotIn("own-fixture-key-01",str(messages))
            return "OK own-fixture-key-01 shared-fixture-key-01",{"prompt_tokens":10,"completion_tokens":2}
        with patch("nexus.hosted_gateway.complete",side_effect=fake):
            a=g.generate(db.settings(),[{"role":"user","content":"shared-fixture-key-01 own-fixture-key-01 OK"}])
            self.assertNotIn("fixture-key",a)
            g.generate(db.settings(),[{"role":"user","content":"OK"}])
            self.accounts.update_user(self.admin,self.user,{"limits":{"inference":2}})
            with self.assertRaises(ModelError):g.generate(db.settings(),[{"role":"user","content":"OK"}])
        self.assertEqual(seen,["shared-fixture-key-01","own-fixture-key-01"])
        q=self.accounts.summary(self.user);self.assertEqual(q["used"]["inference"],2);self.assertEqual(q["used"]["shared"],1);self.assertEqual(q["used"]["output_tokens"],4)
        self.assertNotIn("shared-fixture-key",json.dumps(self.accounts.admin_state(self.admin)))
        self.assertNotIn("own-fixture-key",json.dumps(self.accounts.admin_state(self.admin)))
    def test_no_shared_without_optin_and_filtered_never_fallback(self):
        self.shared_setup();db=Store(self.root/"workspace");db.update_settings({"provider":"hybrid","cloud_consent":True,"parallel_cloud":2,"provider_order":"groq","cloud_timeout":45})
        class Throttle:
            def accept(self,*args):return True
        g=HostedGateway(db,self.accounts,self.user,InferenceGate(),Throttle(),RouteHealth())
        self.accounts.shared_optin(self.user,False)
        self.assertEqual([s for s,p in g.routes(db.settings(),{"own":self.accounts.credentials(self.user),"shared":self.accounts.shared_credentials()},self.accounts.summary(self.user))],["own"])
        self.accounts.shared_optin(self.user,True)
        with patch("nexus.hosted_gateway.complete",side_effect=ProviderError("filtered","Refused")) as fake:
            with self.assertRaises(ModelError) as err:g.generate(db.settings(),[{"role":"user","content":"OK"}])
            self.assertEqual(err.exception.code,"filtered");self.assertEqual(fake.call_count,1)
    def test_real_overlap_with_two_fixture_inferences(self):
        db=Store(self.root/"overlap-workspace");db.update_settings({"provider":"hybrid","cloud_consent":True,"parallel_cloud":2,"provider_order":"groq","cloud_daily_limit":0})
        self.accounts.save_provider(self.user,"groq",{"key":"fixture-key-for-overlap","model":"fixture","enabled":True,"daily_limit":0})
        class Throttle:
            def accept(self,*args):return True
        g=HostedGateway(db,self.accounts,self.user,InferenceGate(),Throttle(),RouteHealth())
        barrier=threading.Barrier(2)
        def fake(*args,**kwargs):
            barrier.wait(timeout=5);return "OK",{"completion_tokens":1}
        with patch("nexus.hosted_gateway.complete",side_effect=fake):
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                futures=[pool.submit(g.generate,db.settings(),[{"role":"user","content":"OK"}]) for _ in range(2)]
                self.assertEqual([f.result(timeout=8) for f in futures],["OK","OK"])
        self.assertEqual(self.accounts.summary(self.user)["used"]["inference"],2)
    def test_health_rank_and_cooldown(self):
        h=RouteHealth();env={"GROQ_API_KEY":"fixture-key","GROQ_MODEL":"fast","GROQ_ALLOW":"true","NVIDIA_API_KEY":"fixture-key-2","NVIDIA_MODEL":"slow","NVIDIA_ALLOW":"true"}
        g=Provider.load("groq",env);n=Provider.load("nvidia",env);h.record("own",g,latency=.5);h.record("own",n,ProviderError("timeout","Timeout"))
        self.assertLess(h.rank("own",g,1),h.rank("own",n,0))
    def test_immediate_admission_parallel_and_conflict(self):
        import queue
        q=JobScheduler(5,lambda:2,immediate=True)
        p=lambda id,scope:(id,lambda:None,None,scope,True)
        q.put_nowait(p("one",("run","one")));self.assertEqual(q.get()[0],"one")
        with self.assertRaises(queue.Full):q.put_nowait(p("conflict",("run","one")))
        q.put_nowait(p("two",("run","two")));self.assertEqual(q.get()[0],"two")
        with self.assertRaises(queue.Full):q.put_nowait(p("three",("run","three")))
        q.task_done("one");q.task_done("two");q.close()
    def test_inference_gate_enforces_global_and_per_user(self):
        g=InferenceGate(2)
        self.assertTrue(g.acquire("user",1,wait=0));self.assertFalse(g.acquire("user",1,wait=0))
        self.assertTrue(g.acquire("admin",4,True,wait=0));self.assertFalse(g.acquire("other",2,wait=0))
        g.release("user");self.assertTrue(g.acquire("other",2,wait=0));g.release("admin");g.release("other")
        self.assertEqual(g.snapshot()["active"],0)

if __name__=="__main__":unittest.main()
