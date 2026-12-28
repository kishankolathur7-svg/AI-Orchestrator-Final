"""Remote GPU tests use a fake transport; no cloud requests or credits are spent."""
import concurrent.futures
import io
import json
import os
import pathlib
import tempfile
import unittest
from unittest.mock import patch
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from nexus.accounts import Accounts
from nexus.hosted_remote import RemoteGPUConfig
from nexus.hosted_openvino import HostedOpenVINOConfig
from nexus.models import ModelError
from nexus.providers import ProviderError
from server import Config,create_app

URL="https://gpu.fixture.invalid/v1/chat/completions"
KEY="remote-test-token-not-real"
MODEL="fixture-model"
MSG=[{"role":"user","content":"Say OK"}]

class FakeTransport:
    def __init__(self):
        self.calls=[]
    def open(self,req,timeout):
        self.calls.append((req,timeout))
        return io.BytesIO(json.dumps({"choices":[{"message":{"content":"OK "+KEY},"finish_reason":"stop"}],
                                     "usage":{"prompt_tokens":7,"completion_tokens":2}}).encode())

class RemoteGPUConfigTests(unittest.TestCase):
    def test_operator_only_validation(self):
        env={"NEXUS_REMOTE_GPU_ENABLED":"true","NEXUS_REMOTE_GPU_URL":URL,
             "NEXUS_REMOTE_GPU_API_KEY":KEY,"NEXUS_REMOTE_GPU_MODEL":MODEL}
        with patch.dict(os.environ,{},clear=True):self.assertIsNone(RemoteGPUConfig.from_env())
        with patch.dict(os.environ,env,clear=True):
            cfg=RemoteGPUConfig.from_env()
            self.assertFalse(cfg.allow_users);self.assertEqual(cfg.daily_limit,100)
            self.assertNotIn(KEY,repr(cfg));self.assertNotIn(URL,repr(cfg))
        for name,value in [
            ("NEXUS_REMOTE_GPU_URL","http://127.0.0.1/v1/chat/completions"),
            ("NEXUS_REMOTE_GPU_URL","https://user:pass@gpu.fixture.invalid/v1/chat/completions"),
            ("NEXUS_REMOTE_GPU_URL",URL+"?key=foo"),
            ("NEXUS_REMOTE_GPU_URL","https://gpu.fixture.invalid/metadata"),
            ("NEXUS_REMOTE_GPU_URL",URL+"\n"),
            ("NEXUS_REMOTE_GPU_API_KEY","short"),
            ("NEXUS_REMOTE_GPU_MODEL",KEY),
            ("NEXUS_REMOTE_GPU_DAILY_LIMIT","0"),
            ("NEXUS_REMOTE_GPU_MAX_CONCURRENT","5"),
        ]:
            # Trailing whitespace is deliberately stripped from URL config;
            # embedded whitespace is prohibited.
            if value.endswith("\n"):value=value.replace("/v1/","/v1/\n")
            with self.subTest(name=name,value=value),patch.dict(os.environ,{**env,name:value},clear=True):
                with self.assertRaises(ValueError):RemoteGPUConfig.from_env()

class HostedRemoteGPUTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=pathlib.Path(temp.name);self.key=Fernet.generate_key().decode()
        self.accounts=Accounts(self.root,"",self.key)
        self.owner=self.accounts.create("owner","owner-password-long",admin=True)
        self.guest=self.accounts.create("guest","guest-password-long")
        self.cfg=RemoteGPUConfig(URL,KEY,MODEL,False,10,1,1024,4096)
    def app(self,allow=False,cap=10,local=False):
        remote=RemoteGPUConfig(URL,KEY,MODEL,allow,cap,1,1024,4096)
        ov=HostedOpenVINOConfig(self.root,"GPU",False,512,4096) if local else None
        return create_app(Config(self.root,"",self.key,"http://testserver",True,ov,remote))
    def login(self,c,name):
        h={"Origin":"http://testserver"}
        self.assertEqual(c.post("/auth/login",json={"username":name,"password":name+"-password-long"},headers=h).status_code,200)
        h["X-Nexus-Token"]=c.get("/api/account").json()["token"];return h
    def mode(self,c,h,order="remote",consent=True):
        r=c.post("/api/settings",json={"provider":"hybrid","provider_order":order,"cloud_consent":consent,"parallel_cloud":2,"cloud_daily_limit":0},headers=h)
        self.assertEqual(r.status_code,200,r.text)
    def test_consent_exact_http_contract_and_no_key_leak(self):
        app=self.app()
        with TestClient(app) as c:
            self.assertEqual(c.get("/api/state").status_code,401)
            h=self.login(c,"owner");self.mode(c,h,consent=False)
            g=app.state.tenants.items[self.owner].gateway;transport=FakeTransport();g.opener=transport
            self.assertEqual(c.post("/api/model/test",json={"provider":"remote"},headers=h).status_code,400)
            self.assertFalse(transport.calls)
            self.mode(c,h)
            response=c.post("/api/model/test",json={"provider":"remote"},headers=h)
            self.assertEqual(response.status_code,200,response.text);self.assertEqual(response.json()["status"],"done")
            self.assertNotIn(KEY,response.text);self.assertEqual(len(transport.calls),1)
            req,timeout=transport.calls[0]
            self.assertEqual(req.full_url,URL);self.assertEqual(req.get_header("Authorization"),"Bearer "+KEY)
            payload=json.loads(req.data);self.assertEqual(payload["model"],MODEL)
            self.assertLessEqual(payload["max_tokens"],128);self.assertFalse(payload["stream"])
            self.assertLessEqual(timeout,20)
            state=c.get("/api/state")
            self.assertNotIn(KEY,state.text);self.assertNotIn(URL,state.text)
            self.assertNotIn(KEY,c.get("/api/account").text)
            card=next(p for p in state.json()["inference"]["providers"] if p["id"]=="remote")
            self.assertEqual(card["status"],"last success");self.assertEqual(card["pool_used"],1)
            self.assertEqual(state.json()["inference"]["last_route"]["provider"],"remote")
            self.assertEqual(self.accounts.summary(self.owner)["used"]["output_tokens"],2)
            # Regular HTTP callers cannot supply a server endpoint, even if admin.
            self.assertEqual(c.post("/api/settings",json={"remote_url":"https://evil.invalid/v1/chat/completions"},headers=h).status_code,400)
            self.assertEqual(c.post("/api/account",json={"provider":"remote","config":{"key":KEY,"model":MODEL,"enabled":True}},headers=h).status_code,400)
            self.assertEqual(c.post("/api/admin/shared",json={"provider":"remote","config":{"key":KEY,"model":MODEL,"enabled":True}},headers=h).status_code,400)

    def test_cloud_fallback_health_cooldown_and_named_probe(self):
        self.accounts.save_provider(self.owner,"groq",{"key":"fixture-other-key","model":"other","enabled":True,"daily_limit":0})
        app=self.app()
        with TestClient(app) as c:
            h=self.login(c,"owner");self.mode(c,h,order="remote,groq")
            g=app.state.tenants.items[self.owner].gateway
            calls=[]
            def fake(p,messages,limit,opener,timeout):
                calls.append(p.name)
                self.assertNotIn(KEY,str(messages))
                if p.name=="remote":raise ProviderError("network","fixture failure",30)
                return "ok",{"completion_tokens":2}
            with patch("nexus.hosted_gateway.complete",side_effect=fake):
                self.assertEqual(g.generate(g.store.settings(),[{"role":"user","content":KEY}]),"ok")
                self.assertEqual(calls,["remote","groq"])
                self.assertEqual(g.generate(g.store.settings(),MSG),"ok")
                self.assertEqual(calls,["remote","groq","groq"])
                probe=c.post("/api/model/test",json={"provider":"remote"},headers=h).json()
                self.assertEqual(probe["status"],"error")
                self.assertEqual(calls,["remote","groq","groq"]) # cooling down, no fallback
            self.assertEqual(self.accounts.summary(self.owner)["remote_gpu_attempts"],1)
            card=next(p for p in c.get("/api/state").json()["inference"]["providers"] if p["id"]=="remote")
            self.assertEqual(card["status"],"cooldown")
            # Policy refusals stop the entire route instead of trying alternate providers.
            g.health.data.clear()
            with patch("nexus.hosted_gateway.complete",side_effect=ProviderError("filtered","Refusal")) as transport:
                with self.assertRaises(ModelError) as e:g.generate(g.store.settings(),MSG)
                self.assertEqual(e.exception.code,"filtered");transport.assert_called_once()

    def test_admin_only_default_and_operator_cap(self):
        app=self.app(cap=1)
        with TestClient(app) as c:
            h=self.login(c,"guest");self.mode(c,h)
            g=app.state.tenants.items[self.guest].gateway;g.opener=FakeTransport()
            self.assertEqual(c.post("/api/model/test",json={"provider":"remote"},headers=h).json()["status"],"error")
            self.assertEqual(len(g.opener.calls),0)
            state=c.get("/api/state").json()
            self.assertFalse(next(p for p in state["inference"]["providers"] if p["id"]=="remote")["configured"])
            self.assertNotIn("remote_gpu_attempts",state["inference"]["account_quota"])
            self.assertNotIn("remote_gpu_attempts",c.get("/api/account").json()["quota"])
            self.assertEqual(c.post("/auth/logout",json={},headers=h).status_code,200)
            h=self.login(c,"owner");self.mode(c,h)
            g=app.state.tenants.items[self.owner].gateway;g.opener=FakeTransport()
            self.assertEqual(c.post("/api/model/test",json={"provider":"remote"},headers=h).json()["status"],"done")
            r=c.post("/api/model/test",json={"provider":"remote"},headers=h).json()
            self.assertEqual(r["status"],"error");self.assertIn("cap reached",r["detail"])
            self.assertEqual(len(g.opener.calls),1)
            self.assertEqual(self.accounts.summary(self.owner)["remote_gpu_attempts"],1)

    def test_regular_shared_optin_and_atomic_gpu_budget(self):
        app=self.app(allow=True,cap=2)
        self.accounts.update_policy(self.owner,{"shared_enabled":True,"shared_total":3})
        self.accounts.update_user(self.owner,self.guest,{"limits":{"shared":1,"inference":3}})
        with TestClient(app) as c:
            h=self.login(c,"guest");self.mode(c,h)
            g=app.state.tenants.items[self.guest].gateway;g.opener=FakeTransport()
            self.assertEqual(c.post("/api/model/test",json={"provider":"remote"},headers=h).json()["status"],"error")
            self.assertEqual(c.post("/api/account",json={"use_shared":True},headers=h).status_code,200)
            self.assertEqual(c.post("/api/model/test",json={"provider":"remote"},headers=h).json()["status"],"done")
            self.assertEqual(c.post("/api/model/test",json={"provider":"remote"},headers=h).json()["status"],"error")
            self.assertEqual(len(g.opener.calls),1)
            self.assertEqual(self.accounts.summary(self.guest)["used"]["shared"],1)
        def reserve(_):
            try:return self.accounts.reserve_remote_inference(self.owner,True,2)
            except ProviderError as e:return e.code
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(reserve,range(2)))
        self.assertEqual(sum(isinstance(x,tuple) for x in results),1)
        self.assertIn("budget",results)
        self.assertEqual(self.accounts.summary(self.owner)["remote_gpu_attempts"],2)

    def test_busy_and_context_fail_fast_with_no_charge(self):
        app=self.app()
        with TestClient(app) as c:
            h=self.login(c,"owner");self.mode(c,h)
            g=app.state.tenants.items[self.owner].gateway;g.opener=FakeTransport()
            slot=app.state.tenants.remote_gpu.slot
            self.assertTrue(slot.acquire(blocking=False))
            try:
                r=c.post("/api/model/test",json={"provider":"remote"},headers=h).json()
                self.assertEqual(r["status"],"error");self.assertIn("busy",r["detail"])
            finally:slot.release()
            with self.assertRaises(ModelError) as e:g.generate(g.store.settings(),[{"role":"user","content":"x"*4200}])
            self.assertIn("context",str(e.exception).lower())
            self.assertEqual(self.accounts.summary(self.owner)["remote_gpu_attempts"],0)
            self.assertEqual(len(g.opener.calls),0)
            self.assertTrue(slot.acquire(blocking=False));slot.release()

    def test_remote_budget_falls_back_to_openvino(self):
        app=self.app(cap=1,local=True)
        with TestClient(app) as c:
            h=self.login(c,"owner");self.mode(c,h,order="remote,openvino")
            g=app.state.tenants.items[self.owner].gateway;g.opener=FakeTransport()
            self.assertEqual(c.post("/api/model/test",json={"provider":"remote"},headers=h).json()["status"],"done")
            with patch.object(app.state.tenants.openvino.engine,"generate",return_value="local") as native:
                self.assertEqual(g.generate(g.store.settings(),MSG),"local")
                native.assert_called_once()
            self.assertEqual(len(g.opener.calls),1)
            self.assertEqual(g.last_route["provider"],"openvino")
