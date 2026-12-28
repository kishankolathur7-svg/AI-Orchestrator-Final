import os,pathlib,tempfile,unittest,uuid
try:
    from cryptography.fernet import Fernet
    from nexus.accounts import Accounts,QuotaError
    from nexus.providers import Provider,ProviderError
    AVAILABLE=True
except ImportError:AVAILABLE=False

@unittest.skipUnless(AVAILABLE and os.getenv("TEST_DATABASE_URL"),"Requires disposable PostgreSQL test database")
class PostgresAdminIntegration(unittest.TestCase):
    def test_schema_and_quota_transactions(self):
        import psycopg
        from psycopg import sql
        url=os.environ["TEST_DATABASE_URL"];schema="nexus_test_"+uuid.uuid4().hex
        try:
            with tempfile.TemporaryDirectory() as d:
                a=Accounts(pathlib.Path(d),url,Fernet.generate_key().decode(),schema=schema)
                owner=a.create("owner","owner-test-password",admin=True)
                user=a.create("guest","guest-test-password")
                a.update_user(owner,user,{"limits":{"project":1,"shared":1}})
                a.charge_action(user,"project")
                with self.assertRaises(QuotaError):a.charge_action(user,"project")
                a.update_policy(owner,{"shared_enabled":True,"shared_total":1})
                a.save_shared(owner,"groq",{"key":"fixture-shared-01","model":"fixture","enabled":True,"daily_limit":0})
                a.shared_optin(user,True)
                p=Provider.load("groq",a.shared_credentials())
                ticket=a.reserve_inference(user,"shared",p)
                a.finish_inference(ticket,"success",.02,{"completion_tokens":3})
                self.assertEqual(a.summary(user)["used"]["output_tokens"],3)
                self.assertEqual(a.admin_state(owner)["shared_used"],1)
                self.assertEqual(a.admin_state(owner)["month"]["attempts"],1)
                # Operator-wide remote GPU limit includes admin and user traffic.
                with self.assertRaises(ProviderError):a.reserve_remote_inference(user,True,1)
                ticket=a.reserve_remote_inference(owner,False,1)
                a.finish_inference(ticket,"success",.01,{"completion_tokens":2})
                self.assertEqual(a.summary(owner)["remote_gpu_attempts"],1)
                with self.assertRaises(ProviderError):a.reserve_remote_inference(owner,False,1)
                self.assertEqual(a.admin_state(owner)["month"]["attempts"],2)

        finally:
            with psycopg.connect(url) as c:c.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
