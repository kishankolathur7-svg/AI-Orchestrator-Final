import io,json,os,pathlib,tempfile,unittest,zipfile,urllib.parse
from unittest.mock import patch
from nexus.providers import Provider, Usage, ProviderError, daily_budget, combined_budget
from nexus.store import Store
from nexus.postgres import translate

try:
    from cryptography.fernet import Fernet
    from fastapi.testclient import TestClient
    from server import Config, create_app
    from nexus.accounts import Accounts
    HOSTED=True
except ImportError:
    HOSTED=False

class DatabaseContracts(unittest.TestCase):
    def test_sql_translation(self):
        self.assertIn("rowid BIGSERIAL",translate("CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY,name TEXT NOT NULL);"))
        self.assertIn("BIGSERIAL PRIMARY KEY",translate("CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY AUTOINCREMENT);"))
        self.assertEqual("SELECT * FROM projects WHERE id=%s",translate("SELECT * FROM projects WHERE id=?"))
        self.assertNotIn("rowid",translate("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL)"))
    def test_no_daily_cap_and_strict_limit(self):
        with tempfile.TemporaryDirectory() as d:
            db=Store(d);u=Usage(db)
            p=Provider.load("groq",{"GROQ_API_KEY":"dummy-testing-key","GROQ_MODEL":"test","GROQ_ALLOW":"true","GROQ_DAILY_LIMIT":"0"})
            self.assertEqual(0,daily_budget("0"));self.assertEqual(12,combined_budget(0,12))
            for _ in range(65):u.reserve(p,"test","",0)
            self.assertEqual(65,u.counts()["groq"])
            with self.assertRaises(ProviderError):u.reserve(p,"test","",65)

@unittest.skipUnless(HOSTED,"Install hosted requirements")
class HostedConfigurationTests(unittest.TestCase):
    def config(self,url):
        with patch.dict(os.environ,{"NEXUS_PUBLIC_ORIGIN":"https://demo.example.com",
             "NEXUS_DEV_MODE":"false","DATABASE_URL":url,"NEXUS_ENCRYPTION_KEY":Fernet.generate_key().decode()},clear=True):
            return Config.from_env()
    def test_neon_default_connection_is_upgraded_to_verified_tls(self):
        import certifi
        for suffix in ("?sslmode=require&channel_binding=require","?channel_binding=require"):
            url="postgresql://fixture:p%40ss@ep-example.ap-southeast-1.aws.neon.tech/demo"+suffix
            cfg=self.config(url)
            parsed=urllib.parse.urlsplit(cfg.url)
            q=urllib.parse.parse_qs(parsed.query)
            self.assertEqual(parsed.netloc,urllib.parse.urlsplit(url).netloc)
            self.assertEqual(parsed.path,"/demo")
            self.assertEqual(q["sslmode"],["verify-full"])
            self.assertEqual(q["sslrootcert"],[certifi.where()])
            self.assertEqual(q["channel_binding"],["require"])
    def test_neon_preserves_explicit_certificate_configuration(self):
        cfg=self.config("postgresql://fixture:fixture@ep-example.neon.tech/demo?sslmode=verify-full&sslrootcert=%2Fetc%2Fca.crt")
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(cfg.url).query)["sslrootcert"],["/etc/ca.crt"])
    def test_unsafe_or_ambiguous_configuration_remains_rejected(self):
        for host,query in (("db.example.com","sslmode=require"),("ep-example.neon.tech.evil.example","sslmode=require"),
                           ("ep-example.neon.tech","sslmode=disable"),("ep-example.neon.tech","sslmode=require&sslmode=verify-full"),
                           ("ep-example.neon.tech","sslmode=require&host=db.example.com")):
            with self.subTest(host=host,query=query):
                with self.assertRaisesRegex(ValueError,"verify-full"):
                    self.config("postgresql://fixture:fixture@"+host+"/demo?"+query)

@unittest.skipUnless(HOSTED,"Install hosted requirements")
class HostedTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=pathlib.Path(self.temp.name);self.origin="http://testserver"
        self.url=""
        self.cfg=Config(self.root,self.url,Fernet.generate_key().decode(),self.origin,True)
        self.accounts=Accounts(self.root,self.url,self.cfg.key)
        self.alice=self.accounts.create("alice","alice-password-long")
        self.bob=self.accounts.create("bob","bob-password-long")
        self.client=TestClient(create_app(self.cfg),base_url=self.origin);self.client.__enter__();self.addCleanup(self.client.__exit__,None,None,None)
    def login(self,name):
        r=self.client.post("/auth/login",json={"username":name,"password":name+"-password-long"},headers={"Origin":self.origin});self.assertEqual(r.status_code,200,r.text)
        self.token=self.client.get("/api/account").json()["token"]
    def post(self,path,data,token=True):
        return self.client.post(path,json=data,headers={"Origin":self.origin,**({"X-Nexus-Token":self.token} if token else {})})
    def test_latest_login_interface_is_served(self):
        page=self.client.get("/login")
        self.assertEqual(page.status_code,200)
        self.assertIn('Welcome back.',page.text)
        self.assertIn('id="passwordToggle"',page.text)
        self.assertIn('class="login-layout"',page.text)
        script=self.client.get("/hosted.js")
        self.assertEqual(script.status_code,200)
        self.assertIn('aria-pressed',script.text)
    def test_auth_csrf_and_isolation(self):
        self.assertEqual(self.client.get("/api/state").status_code,401)
        self.assertEqual(self.client.post("/auth/login",json={}).status_code,403)
        self.login("alice");self.assertEqual(self.post("/api/project",{"name":"Secret"},False).status_code,403)
        r=self.post("/api/project",{"name":"Alice project"});self.assertEqual(r.status_code,200,r.text);project=r.json()["id"]
        r=self.post("/api/project/import",{"project":project,"confirm":"IMPORT","files":[{"path":"main.py","content":"print('alice')"}]});self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.post("/api/run/test",{"id":"any"}).status_code,403)
        self.assertEqual(self.post("/api/settings",{"provider":"openvino","model_path":"/etc"}).status_code,400)
        self.assertEqual(self.post("/auth/logout",{}).status_code,200)
        self.login("bob")
        self.assertFalse(self.client.get("/api/state").json()["projects"])
        self.assertEqual(self.client.get("/api/project/export",params={"project":project}).status_code,400)
        self.assertEqual(self.post("/api/project/import",{"project":project,"confirm":"IMPORT","files":[]}).status_code,400)
    def test_keys_never_returned(self):
        self.login("alice");secret="mock-api-secret-123456"
        r=self.post("/api/account",{"provider":"groq","config":{"key":secret,"model":"mock-model","enabled":True,"daily_limit":0}})
        self.assertEqual(r.status_code,200,r.text)
        self.assertNotIn(secret,self.client.get("/api/account").text);self.assertNotIn(secret,self.client.get("/api/state").text)
        stored=self.accounts.db.one("SELECT credentials FROM accounts WHERE id=?",(self.alice,))["credentials"]
        self.assertNotIn(secret,stored);self.assertEqual(self.accounts.credentials(self.alice)["GROQ_API_KEY"],secret)
        with zipfile.ZipFile(io.BytesIO(self.client.get("/api/export").content)) as z:
            self.assertFalse(any(secret.encode() in z.read(name) for name in z.namelist()))
        self.assertEqual(self.post("/auth/logout",{}).status_code,200)
        self.login("bob");self.assertFalse(self.client.get("/api/account").json()["providers"][0]["has_key"])
    def test_quota_and_secure_defaults(self):
        self.login("alice")
        r=self.post("/api/settings",{"cloud_daily_limit":0});self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.client.get("/api/state").json()["inference"]["limit"],100)
        gpu=next(p for p in self.client.get("/api/state").json()["inference"]["providers"] if p["id"]=="remote")
        self.assertEqual(gpu["status"],"disabled")
        self.assertFalse(gpu["configured"])

        self.assertEqual(self.client.get("/healthz").json(),{"status":"ok"})

@unittest.skipUnless(HOSTED and os.getenv("TEST_DATABASE_URL"),"Requires dedicated PostgreSQL test database")
class PostgresIntegration(unittest.TestCase):
    def test_workspace_transactions_and_export(self):
        import psycopg
        from psycopg import sql
        from nexus.postgres import PostgresStore
        from nexus.store import uid
        from nexus.service import Nexus
        schema="nexus_test_"+uid();url=os.environ["TEST_DATABASE_URL"]
        try:
            with tempfile.TemporaryDirectory() as d:
                db=PostgresStore(d,url,schema);app=Nexus(d,store=db)
                try:
                    p=app.post("/api/project",{"name":"PG project"})["id"]
                    app.post("/api/project/import",{"project":p,"confirm":"IMPORT","files":[{"path":"app.py","content":"print(1)"}]})
                    r=app.post("/api/run/create",{"project":p,"goal":"Plan","manual":True,"stack":"python"})["id"]
                    self.assertEqual(app.engineering.get(r)["project"],p)
                    app.governance.audit("test",p,"test");self.assertTrue(app.governance.integrity()["valid"])
                    provider=Provider.load("groq",{"GROQ_API_KEY":"mock-key","GROQ_MODEL":"mock","GROQ_ALLOW":"true","GROQ_DAILY_LIMIT":"0"})
                    usage=app.gateway.usage;num=usage.reserve(provider,"test",r,0);usage.finish(num,"success",.01)
                    self.assertEqual(usage.counts()["groq"],1)
                    # Exercise actual driver pipelining and batched state on the
                    # disposable schema, including deterministic result order.
                    snapshot=app.state()
                    self.assertTrue(any(x["id"]==p for x in snapshot["projects"]))
                    self.assertTrue(any(x["id"]==r for x in snapshot["runs"]))
                    counts,recent=usage.report_snapshot()
                    self.assertEqual(counts["groq"],1)
                    self.assertEqual(recent[0]["status"],"success")
                    with zipfile.ZipFile(io.BytesIO(app.export())) as z:self.assertIn("records.json",z.namelist())
                finally:app.scheduler_stop.set();app.queue.close()
        finally:
            with psycopg.connect(url) as c:c.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
