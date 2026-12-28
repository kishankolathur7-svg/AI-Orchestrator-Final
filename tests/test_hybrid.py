import io,json,os,pathlib,tempfile,threading,unittest,urllib.error
from unittest.mock import patch
from nexus.models import Gateway,ModelError
from nexus.providers import Provider,ProviderError,read_env,remote_url,complete,Usage
from nexus.store import Store
from nexus.quality import scan,is_test

class Response(io.BytesIO):
    def __enter__(self):return self
    def __exit__(self,*a):self.close()

class MockNetwork:
    def __init__(self,replies):self.replies=list(replies);self.calls=[];self.timeouts=[]
    def open(self,req,timeout):
        self.calls.append(req);self.timeouts.append(timeout)
        x=self.replies.pop(0)
        if isinstance(x,int):raise urllib.error.HTTPError(req.full_url,x,"SECRET RESPONSE BODY",{"Retry-After":"60"},None)
        if isinstance(x,Exception):raise x
        return Response(json.dumps(x).encode())
def response(content="result",finish="stop"):
    return {"choices":[{"message":{"content":content},"finish_reason":finish}],"usage":{"prompt_tokens":12,"completion_tokens":5}}

class HybridTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.temp.name)
        self.db=Store(self.root/"data")
        self.path=self.root/".env"
        self.path.write_text("GROQ_API_KEY=secret-groq-test\nGROQ_MODEL=example-coder\nGROQ_CODING_MODEL=engineer\nGROQ_ALLOW=true\nGROQ_DAILY_LIMIT=2\nNVIDIA_API_KEY=secret-nvidia-test\nNVIDIA_MODEL=example-review\nNVIDIA_ALLOW=true\nNVIDIA_DAILY_LIMIT=5\n",encoding="utf-8")
        self.db.update_settings({"provider":"hybrid","cloud_consent":True,"provider_order":"groq,nvidia","cloud_daily_limit":5})
        self.msg=[{"role":"user","content":"Create a test."}]
        self.patch=patch.dict(os.environ,{},clear=True);self.patch.start()
    def tearDown(self):self.patch.stop();self.temp.cleanup()
    def gateway(self,replies):self.net=MockNetwork(replies);return Gateway(self.db,self.path,self.net)
    def cfg(self,**kw):return {**self.db.settings(),**kw}
    def test_key_never_returned(self):
        g=self.gateway([response("secret-groq-test")])
        self.assertEqual(g.generate(self.cfg(role="backend"),[{"role":"user","content":"secret-groq-test"}]),"[REDACTED]")
        body=json.loads(self.net.calls[0].data)
        self.assertEqual(body["model"],"engineer")
        self.assertNotIn("secret-groq-test",str(body))
        self.assertEqual(self.net.calls[0].get_header("Authorization"),"Bearer secret-groq-test")
        self.assertNotIn("secret-groq-test",json.dumps(g.report(self.cfg())))
    def test_role_specific_routing(self):
        with self.path.open("a") as f:f.write("NEXUS_REVIEW_ORDER=nvidia,groq\n")
        g=self.gateway([response()])
        self.assertEqual(g.generate(self.cfg(role="qa"),self.msg),"result")
        self.assertEqual(g.last_route["provider"],"nvidia")
    def test_model_field_cannot_contain_key(self):
        env=read_env(self.path);env["GROQ_MODEL"]=env["GROQ_API_KEY"]
        self.assertFalse(Provider.load("groq",env).enabled)
    def test_global_budget_cannot_be_raced(self):
        usage=Usage(self.db);provider=Provider.load("groq",read_env(self.path))
        results=[]
        def reserve():
            try:usage.reserve(provider,"qa","",1);results.append("ok")
            except ProviderError:results.append("blocked")
        threads=[threading.Thread(target=reserve) for _ in range(4)]
        for t in threads:t.start()
        for t in threads:t.join()
        self.assertEqual(results.count("ok"),1)
        self.assertEqual(results.count("blocked"),3)
    def test_rate_limit_fallback_and_cooldown(self):
        g=self.gateway([429,response(),response("second")])
        self.assertEqual(g.generate(self.cfg(),self.msg),"result")
        self.assertEqual(g.last_route["provider"],"nvidia")
        self.assertEqual(g.generate(self.cfg(),self.msg),"second")
        self.assertEqual(len(self.net.calls),3)
        self.assertEqual(g.usage.counts(),{"groq":1,"nvidia":2})
        self.assertEqual(g.usage.recent()[-1]["status"],"rate_limit")
    def test_consent_revocation_overrides_saved_run(self):
        g=self.gateway([]);frozen=self.cfg()
        self.db.update_settings({"cloud_consent":False})
        with self.assertRaises(ModelError):g.generate(frozen,self.msg)
        self.assertFalse(self.net.calls)
    def test_local_selection_no_cloud(self):
        g=self.gateway([])
        with patch.object(g.local,"generate",return_value="local") as mocked:
            self.assertEqual(g.generate(self.cfg(provider="openvino"),self.msg),"local")
        self.assertFalse(self.net.calls);mocked.assert_called_once()
    def test_daily_budget_persists_restart(self):
        g=self.gateway([response(),response(),response()])
        for _ in range(3):g.generate(self.cfg(),self.msg)
        self.assertEqual(g.usage.counts(),{"groq":2,"nvidia":1})
        self.db.update_settings({"cloud_daily_limit":3})
        newer=self.gateway([])
        with self.assertRaises(ModelError):newer.generate(self.cfg(),self.msg)
        self.assertFalse(self.net.calls)
    def test_http_errors_are_redacted_and_counted(self):
        g=self.gateway([401,402])
        with self.assertRaises(ModelError) as e:g.generate(self.cfg(),self.msg)
        self.assertNotIn("SECRET RESPONSE BODY",str(e.exception))
        self.assertEqual({r["status"] for r in g.usage.recent()},{"auth","billing"})
    def test_direct_connection_probe_uses_short_network_timeout_and_no_wait(self):
        g=self.gateway([response("OK")])
        self.assertEqual(g.generate(self.cfg(role="connection_test",probe_provider="groq"),self.msg),"OK")
        self.assertEqual(self.net.timeouts,[20])
        for _ in range(4):self.assertTrue(g.slots.acquire(blocking=False))
        try:
            with self.assertRaisesRegex(ModelError,"currently busy"):
                g.generate(self.cfg(role="connection_test",probe_provider="groq"),self.msg)
        finally:
            for _ in range(4):g.slots.release()
        self.assertEqual(len(self.net.calls),1)
    def test_probe_does_not_fallback(self):
        g=self.gateway([429])
        with self.assertRaises(ModelError):g.generate(self.cfg(probe_provider="groq"),self.msg)
        self.assertEqual(len(self.net.calls),1)
    def test_truncated_response_falls_back(self):
        g=self.gateway([response("half-file","length"),response("complete")])
        self.assertEqual(g.generate(self.cfg(),self.msg),"complete")
        self.assertEqual(g.usage.recent()[-1]["status"],"truncated")
    def test_cloud_output_limit_and_local_limit_are_independent(self):
        g=self.gateway([response()])
        self.db.update_settings({"cloud_output_tokens":8192,"cloud_retries":0})
        g.generate(self.cfg(role="backend",max_tokens=128),self.msg)
        self.assertEqual(json.loads(self.net.calls[0].data)["max_tokens"],8192)
        self.assertGreater(self.net.timeouts[0],90)
    def test_provider_token_cap_is_enforced(self):
        with self.path.open("a") as f:f.write("GROQ_MAX_OUTPUT_TOKENS=1024\n")
        g=self.gateway([response()])
        g.generate(self.cfg(role="backend"),self.msg)
        self.assertEqual(json.loads(self.net.calls[0].data)["max_tokens"],1024)
    def test_filtered_response_stops_without_fallback_or_decomposition(self):
        g=self.gateway([response("not accepted","content_filter"),response()])
        with self.assertRaises(ModelError) as err:g.generate(self.cfg(role="backend"),self.msg)
        self.assertEqual(err.exception.code,"filtered")
        self.assertEqual(len(self.net.calls),1)
        self.assertEqual(g.usage.recent()[0]["status"],"filtered")
    def test_network_timeout_is_distinct_and_fallback_recovers(self):
        g=self.gateway([TimeoutError(),response()])
        self.assertEqual(g.generate(self.cfg(role="backend"),self.msg),"result")
        self.assertEqual(g.usage.recent()[-1]["status"],"timeout")
        self.assertEqual(g.last_route["provider"],"nvidia")
    def test_truncation_retries_with_larger_budget(self):
        g=self.gateway([response("partial","length"),response("complete")])
        self.assertEqual(g.generate(self.cfg(role="backend",provider_order="groq"),self.msg),"complete")
        self.assertEqual([json.loads(r.data)["max_tokens"] for r in self.net.calls],[4096,8192])
        self.assertEqual(g.usage.counts(),{"groq":2})
        self.assertIn("Recovered on retry",g.usage.recent()[0]["detail"])
    def test_transient_retry_is_bounded_and_counted(self):
        g=self.gateway([TimeoutError(),response("recovered")])
        self.assertEqual(g.generate(self.cfg(role="backend",provider_order="groq"),self.msg),"recovered")
        self.assertEqual(len(self.net.calls),2)
        self.assertGreaterEqual(self.net.timeouts[1],self.net.timeouts[0])
        self.assertEqual(g.usage.counts(),{"groq":2})
    def test_retry_rechecks_cooldown_after_early_wakeup(self):
        g=self.gateway([TimeoutError(),response("recovered")])
        clock=[100.0];sleeps=[]
        def early_wake(seconds):
            sleeps.append(seconds)
            # Simulate Windows waking before the monotonic cooldown expires.
            clock[0]+=max(0,seconds-.05) if len(sleeps)==1 else seconds
        with patch("nexus.models.time.monotonic",side_effect=lambda:clock[0]), \
             patch("nexus.models.time.sleep",side_effect=early_wake), \
             patch("nexus.models.random.uniform",return_value=0.0):
            self.assertEqual(g.generate(self.cfg(role="backend",provider_order="groq"),self.msg),"recovered")
        self.assertGreaterEqual(len(sleeps),2)
        self.assertEqual(len(self.net.calls),2)
        self.assertEqual(g.usage.counts(),{"groq":2})
    def test_retry_does_not_bypass_budget(self):
        self.db.update_settings({"cloud_daily_limit":1})
        g=self.gateway([TimeoutError(),response()])
        with self.assertRaises(ModelError):g.generate(self.cfg(role="backend"),self.msg)
        self.assertEqual(len(self.net.calls),1)
        self.assertEqual(g.report(self.cfg())["providers"][0]["status"],"budget exhausted")
    def test_optional_health_probe_is_cached_and_uses_no_project_context(self):
        self.db.update_settings({"cloud_preflight":True,"provider_order":"nvidia","cloud_daily_limit":5})
        g=self.gateway([response("OK"),response("first"),response("second")])
        cfg=self.cfg(role="backend",run_id="approved")
        private=[{"role":"user","content":"Private project context"}]
        self.assertEqual(g.generate(cfg,private),"first")
        self.assertEqual(g.generate(cfg,private),"second")
        self.assertEqual(len(self.net.calls),3)
        self.assertNotIn("Private project context",self.net.calls[0].data.decode())
        self.assertEqual(g.usage.recent()[-1]["role"],"health_check")
    def test_optional_health_probe_skipped_if_one_request_remains(self):
        self.db.update_settings({"cloud_preflight":True,"cloud_daily_limit":1,"provider_order":"groq"})
        g=self.gateway([response("actual")])
        self.assertEqual(g.generate(self.cfg(role="backend",run_id="approved"),self.msg),"actual")
        self.assertEqual(len(self.net.calls),1)
        self.assertEqual(g.usage.recent()[0]["role"],"backend")
    def test_rate_limit_retry_after_and_no_automatic_retry(self):
        g=self.gateway([429,response()])
        with self.assertRaises(ModelError):g.generate(self.cfg(role="backend",provider_order="groq"),self.msg)
        self.assertEqual(len(self.net.calls),1)
        p=Provider.load("groq",read_env(self.path),"backend")
        self.assertGreater(g.cooldown_until(p),0)
    def test_openrouter_paid_model_rejected(self):
        p=Provider.load("openrouter",{"OPENROUTER_ALLOW":"true","OPENROUTER_API_KEY":"k","OPENROUTER_MODEL":"vendor/paid"})
        self.assertFalse(p.enabled)
        p=Provider.load("openrouter",{"OPENROUTER_ALLOW":"true","OPENROUTER_API_KEY":"k","OPENROUTER_MODEL":"openrouter/free"})
        self.assertTrue(p.enabled)
    def test_remote_endpoint_validation(self):
        self.assertFalse(remote_url("http://remote.example/v1/chat/completions"))
        self.assertFalse(remote_url("https://a:b@remote.example/v1/chat/completions"))
        self.assertFalse(remote_url("https://remote.example/v1/chat/completions?key=secret"))
        self.assertTrue(remote_url("https://remote.example/v1/chat/completions"))
        self.assertTrue(remote_url("http://127.0.0.1:8000/v1/chat/completions"))
    def test_env_uses_os_override_no_interpolation(self):
        self.path.write_text("GROQ_API_KEY=$OTHER\nGROQ_MODEL=\"a\"\n")
        self.assertEqual(read_env(self.path)["GROQ_API_KEY"],"$OTHER")
        with patch.dict(os.environ,{"GROQ_API_KEY":"override"}):self.assertEqual(read_env(self.path)["GROQ_API_KEY"],"override")
    def test_recovery_pending_usage_counted(self):
        g=self.gateway([])
        g.usage.reserve(Provider.load("groq",read_env(self.path)),"qa","",5)
        g2=self.gateway([])
        self.assertEqual(g2.usage.recent()[0]["status"],"interrupted")
        self.assertEqual(g2.usage.counts()["groq"],1)
    def test_security_scan_locations_not_contents(self):
        result=scan({"app.py":"app.run(debug=True)\napi_key = 'dummy-sensitive-credential-123'\n"})
        self.assertEqual(len(result),2)
        self.assertNotIn("dummy-sensitive",str(result))
        self.assertTrue(is_test("src/tests/test_x.py"));self.assertTrue(is_test("src/x.spec.js"));self.assertFalse(is_test("src/app.py"))
if __name__=="__main__":unittest.main()
