import pathlib
import tempfile
import unittest
from unittest.mock import patch
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from nexus.accounts import Accounts
from nexus.hosted_openvino import HostedOpenVINOConfig
from nexus.models import ModelError
from nexus.providers import ProviderError
from server import Config, create_app

class HostedOpenVINOTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=pathlib.Path(temp.name)
        self.model=self.root/"private-model-folder";self.model.mkdir()
        (self.model/"openvino_model.xml").touch()
        self.key=Fernet.generate_key().decode()
        self.accounts=Accounts(self.root,"",self.key)
        self.owner=self.accounts.create("owner","owner-password-long",admin=True)
        self.guest=self.accounts.create("guest","guest-password-long")
    def app(self,allow=False):
        a=create_app(Config(self.root,"",self.key,"http://testserver",True,HostedOpenVINOConfig(self.model,"GPU",allow,512,4096)))
        return a
    def login(self,c,name):
        h={"Origin":"http://testserver"}
        self.assertEqual(c.post("/auth/login",json={"username":name,"password":name+"-password-long"},headers=h).status_code,200)
        h["X-Nexus-Token"]=c.get("/api/account").json()["token"]
        return h
    def mode(self,c,h,provider="openvino",**kw):
        r=c.post("/api/settings",json={"provider":provider,"max_tokens":1024,**kw},headers=h)
        self.assertEqual(r.status_code,200,r.text)
    def test_authenticated_local_and_secret_path(self):
        a=self.app()
        with TestClient(a) as c:
            self.assertEqual(c.get("/api/state").status_code,401)
            h=self.login(c,"owner")
            self.mode(c,h)
            ov=a.state.tenants.openvino
            with patch.object(ov.engine,"generate",return_value="OK") as native, patch("nexus.hosted_gateway.complete") as cloud:
                r=c.post("/api/model/test",json={"provider":"openvino"},headers=h)
                self.assertEqual(r.status_code,200,r.text)
                self.assertEqual(r.json()["status"],"done")
                native.assert_called_once()
                cfg=native.call_args.args[0]
                self.assertEqual(cfg["model_path"],str(self.model))
                self.assertEqual(cfg["device"],"GPU")
                self.assertEqual(cfg["max_tokens"],128)
                cloud.assert_not_called()
            state=c.get("/api/state")
            self.assertNotIn(str(self.model),state.text)
            self.assertEqual(state.json()["inference"]["last_route"]["provider"],"openvino")
            self.assertEqual(state.json()["inference"]["account_quota"]["used"]["inference"],1)
            self.assertEqual(state.json()["inference"]["limit"],0)
            self.assertEqual(c.post("/api/settings",json={"provider":"openvino","model_path":"/etc"},headers=h).status_code,400)
            self.assertEqual(c.post("/auth/logout",json={},headers=h).status_code,200)
            h=self.login(c,"guest")
            self.assertEqual(c.post("/api/settings",json={"provider":"openvino"},headers=h).status_code,400)
            cards=c.get("/api/state").json()["inference"]["providers"]
            self.assertFalse(next(p for p in cards if p["id"]=="openvino")["configured"])
    def test_regular_quota_and_shared_single_engine(self):
        a=self.app(True)
        self.accounts.update_user(self.owner,self.guest,{"limits":{"inference":1}})
        with TestClient(a) as c:
            h=self.login(c,"guest");self.mode(c,h)
            ov=a.state.tenants.openvino
            with patch.object(ov.engine,"generate",return_value="OK") as native:
                self.assertEqual(c.post("/api/model/test",json={"provider":"openvino"},headers=h).json()["status"],"done")
                result=c.post("/api/model/test",json={"provider":"openvino"},headers=h).json()
                self.assertEqual(result["status"],"error")
                self.assertIn("quota",result["detail"].lower())
                native.assert_called_once()
            self.assertEqual(self.accounts.summary(self.guest)["used"]["inference"],1)
            self.assertEqual(self.accounts.summary(self.guest)["used"]["shared"],0)
            self.assertEqual(c.post("/auth/logout",json={},headers=h).status_code,200)
            h=self.login(c,"owner");self.mode(c,h)
            self.assertIs(a.state.tenants.items[self.owner].gateway.server_openvino,a.state.tenants.items[self.guest].gateway.server_openvino)
            g=a.state.tenants.items[self.owner].gateway
            ov.slot.acquire()
            try:
                with self.assertRaises(ModelError) as e:g.generate(g.store.settings(),[{"role":"user","content":"OK"}])
                self.assertEqual(e.exception.code,"busy")
            finally:ov.slot.release()
            self.assertEqual(self.accounts.summary(self.owner)["used"]["inference"],0)
    def test_hybrid_local_fallback_and_cloud_consent(self):
        self.accounts.save_provider(self.owner,"groq",{"key":"test-secret-fixture","model":"fixture","enabled":True,"daily_limit":0})
        a=self.app()
        with TestClient(a) as c:
            h=self.login(c,"owner")
            self.mode(c,h,"hybrid",provider_order="groq,openvino",cloud_consent=False)
            g=a.state.tenants.items[self.owner].gateway
            ov=a.state.tenants.openvino
            msg=[{"role":"user","content":"test-secret-fixture OK"}]
            with patch.object(ov.engine,"generate",return_value="OK") as native,patch("nexus.hosted_gateway.complete") as cloud:
                self.assertEqual(g.generate(g.store.settings(),msg),"OK")
                cloud.assert_not_called();self.assertNotIn("test-secret-fixture",str(native.call_args))
            self.mode(c,h,"hybrid",provider_order="groq,openvino",cloud_consent=True)
            with patch.object(ov.engine,"generate",return_value="local") as native,patch("nexus.hosted_gateway.complete",side_effect=ProviderError("network","Fixture network failure")) as cloud:
                self.assertEqual(g.generate(g.store.settings(),msg),"local")
                self.assertTrue(cloud.called);native.assert_called_once()
            # Explicitly first-priority local route must not call providers.
            self.mode(c,h,"hybrid",provider_order="openvino,groq",cloud_consent=True)
            with patch.object(ov.engine,"generate",return_value="local"),patch("nexus.hosted_gateway.complete") as cloud:
                self.assertEqual(g.generate(g.store.settings(),msg),"local");cloud.assert_not_called()
            # A cloud policy refusal is never retried on the local engine.
            g.health.data.clear()
            self.mode(c,h,"hybrid",provider_order="groq,openvino",cloud_consent=True)
            with patch.object(ov.engine,"generate") as native,patch("nexus.hosted_gateway.complete",side_effect=ProviderError("filtered","Refusal")):
                with self.assertRaises(ModelError) as e:g.generate(g.store.settings(),msg)
                self.assertEqual(e.exception.code,"filtered");native.assert_not_called()
    def test_failure_sanitized_and_context_bounded(self):
        a=self.app()
        with TestClient(a) as c:
            h=self.login(c,"owner");self.mode(c,h)
            g=a.state.tenants.items[self.owner].gateway
            ov=a.state.tenants.openvino
            with patch.object(ov.engine,"generate",side_effect=RuntimeError(str(self.model))) as native:
                with self.assertRaises(ModelError) as e:g.generate(g.store.settings(),[{"role":"user","content":"x"*5000}])
                self.assertEqual(e.exception.code,"context");native.assert_not_called()
                with self.assertRaises(ModelError) as e:g.generate(g.store.settings(),[{"role":"user","content":"OK"}])
                self.assertNotIn(str(self.model),str(e.exception))
                self.assertFalse(ov.slot.locked())
                self.assertEqual(self.accounts.summary(self.owner)["used"]["inference"],1)

if __name__=="__main__":unittest.main()
