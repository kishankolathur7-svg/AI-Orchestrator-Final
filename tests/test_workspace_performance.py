
"""Regression checks for batching and read-only dashboard summaries."""
import json
import tempfile
import unittest
import types
import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from nexus.accounts import Accounts, QuotaError
from nexus.postgres import PostgresStore, Connection
from nexus.providers import utc_day
from nexus.store import Store, uid, now
from server import Config, create_app


class SummaryRegression(unittest.TestCase):
    def test_aggregate_preserves_role_usage_and_pool(self):
        with tempfile.TemporaryDirectory() as temp:
            a=Accounts(Path(temp),"",Fernet.generate_key().decode())
            admin=a.create("owner","owner-password-123",admin=True)
            user=a.create("guest","guest-password-123")
            other=a.create("another","another-password-123")
            a.update_policy(admin,{"shared_total":10,"shared_enabled":True})
            a.shared_optin(user,True)
            day=utc_day()
            values=[
                (day,user,"inference","shared","groq",3,2,20,30),
                (day,user,"inference","own","gemini",4,3,40,50),
                (day,user,"project","","",2,0,0,0),
                (day,user,"chat","","",5,0,0,0),
                (day,user,"meeting","","",1,0,0,0),
                (day,admin,"inference","admin-shared","groq",8,8,80,90),
                (day,other,"inference","shared","groq",2,2,10,10),
                ("2000-01-01",user,"inference","shared","groq",999,999,999,999),
            ]
            with a.db.conn() as c:
                c.executemany("INSERT INTO hosted_usage(day,account_id,category,source,provider,n,successes,input_tokens,output_tokens) VALUES(?,?,?,?,?,?,?,?,?)",values)
            q=a.summary(user)
            self.assertEqual(q["used"],{"inference":7,"shared":3,"project":2,"chat":5,"meeting":1,"successes":5,"input_tokens":60,"output_tokens":80})
            self.assertEqual(q["shared_pool_remaining"],5)
            self.assertTrue(q["use_shared"])
            q=a.summary(admin)
            self.assertEqual(q["used"]["shared"],8)
            self.assertIsNone(q["limits"]["inference"])
            self.assertEqual(q["shared_pool_remaining"],5)
            self.assertEqual(a.summary(other)["used"]["inference"],2)
            with self.assertRaises(QuotaError):a.summary("unknown")
            # Real role policy enforced independently of read-only summary.
            a.update_user(admin,user,{"limits":{"project":2}})
            with self.assertRaises(QuotaError):a.charge_action(user,"project")

    def test_initial_state_batched_and_fresh_after_writes(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);key=Fernet.generate_key().decode()
            a=Accounts(root,"",key);owner=a.create("owner","owner-password-123",admin=True)
            a.save_provider(owner,"groq",{"key":"fixture-only-secret","model":"fixture","enabled":True,"daily_limit":0})
            with TestClient(create_app(Config(root,"",key,"http://testserver",True))) as c:
                h={"Origin":"http://testserver"}
                self.assertEqual(c.post("/auth/login",json={"username":"owner","password":"owner-password-123"},headers=h).status_code,200)
                first=c.get("/api/state")
                self.assertEqual(first.status_code,200)
                self.assertIn("workspace;dur=",first.headers["server-timing"])
                self.assertNotIn("fixture-only-secret",first.text)
                token=first.json()["token"];h["X-Nexus-Token"]=token
                self.assertEqual(c.post("/api/project",json={"name":"Performance fixture"},headers=h).status_code,200)
                state=c.get("/api/state").json()
                self.assertTrue(any(x["name"]=="Performance fixture" for x in state["projects"]))
                self.assertEqual(state["account_role"],"admin")
                self.assertIn("account_quota",state["inference"])

    def test_sqlite_batch_matches_original_queries(self):
        with tempfile.TemporaryDirectory() as temp:
            db=Store(temp)
            for name in ("first","second"):
                db.run("INSERT INTO projects VALUES(?,?,?,?)",(uid(),name,"",now()))
            rs=db.read_batch({"projects":("SELECT * FROM projects ORDER BY created DESC,rowid DESC LIMIT ?",(1,)),"settings":("SELECT * FROM settings",())})
            self.assertEqual(rs["projects"],db.latest("projects",1))
            self.assertEqual({r["key"]:json.loads(r["value"]) for r in rs["settings"]},db.settings())

    def test_pipeline_queues_all_reads_before_fetch(self):
        # Driver contract verified with a fake connection. Actual PostgreSQL test
        # is separate and requires a disposable database.
        events=[]
        class Cur:
            def __init__(self,sql,args):self.sql=sql;self.args=args
            def fetchall(self):
                self.assertion()
                events.append(("fetch",self.sql))
                return [{"arg":self.args[0]}]
            def assertion(self):assert ("sync",) in events
        class Raw:
            @contextmanager
            def pipeline(self):
                events.append(("pipeline",))
                yield
                events.append(("sync",))
            def execute(self,sql,args=()):
                events.append(("execute",sql,args));return Cur(sql,args)
        @contextmanager
        def wrapped():
            yield Connection(Raw(),"nexus_auth")
        store=PostgresStore.__new__(PostgresStore)
        store.conn=wrapped
        module=types.SimpleNamespace(capabilities=types.SimpleNamespace(has_pipeline=lambda:True))
        with patch.dict(sys.modules,{"psycopg":module}):
            got=store.read_batch({"one":("SELECT ?",(1,)),"two":("SELECT ?",(2,))})
        self.assertEqual(got,{"one":[{"arg":1}],"two":[{"arg":2}]})
        self.assertEqual([e[0] for e in events],["pipeline","execute","execute","sync","fetch","fetch"])

if __name__=="__main__":unittest.main()
