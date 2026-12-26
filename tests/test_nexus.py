import tempfile, unittest, json, urllib.request, urllib.error, threading, time, zipfile, io, pathlib
from app import make_server
from nexus.models import ModelError
class FakeGateway:
    """Only used by tests. The real application never fabricates a model response."""
    def __init__(self):self.calls=[]
    def generate(self,cfg,messages):
        self.calls.append(messages)
        if "Draft the entire contents" in messages[-1]["content"]:return "print('approved draft')\n"
        return "Test response with an actionable recommendation."

class NexusTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.gateway=FakeGateway()
        self.server=make_server(self.temp.name,0,self.gateway)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.base=f"http://127.0.0.1:{self.server.server_port}/api/"
        self.token=self.get('state')['token']
    def tearDown(self):
        self.server.nexus.queue.join();self.server.shutdown();self.server.server_close();self.temp.cleanup()
    def get(self,path):return json.load(urllib.request.urlopen(self.base+path))
    def post(self,path,d,token=True):
        headers={"Content-Type":"application/json"}
        if token:headers["X-Nexus-Token"]=self.token
        req=urllib.request.Request(self.base+path,data=json.dumps(d).encode(),headers=headers)
        return json.load(urllib.request.urlopen(req))
    def code(self,path,d,expected):
        with self.assertRaises(urllib.error.HTTPError) as ctx:self.post(path,d)
        self.assertEqual(ctx.exception.code,expected)
    def wait(self):
        self.server.nexus.queue.join()
    def project(self):return self.post('project',{'name':'Test project','brief':'A small application'})['id']
    def connect(self):self.post('settings',{'provider':'ollama','model':'test'})
    def test_roles_and_defaults(self):
        state=self.get('state');self.assertEqual(len(state['agents']),14);self.assertEqual(state['settings']['provider'],'none')
    def test_csrf(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:self.post('project',{'name':'bad'},False)
        self.assertEqual(ctx.exception.code,403)
        req=urllib.request.Request(self.base+'state',headers={'Origin':'https://external.example'})
        with self.assertRaises(urllib.error.HTTPError) as ctx:urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code,403)
    def test_tasks_persistence(self):
        p=self.project();tid=self.post('task',{'title':'Write tests','project':p,'owner':'qa','priority':'high'})['id']
        self.post('task/status',{'id':tid,'status':'done'})
        self.assertEqual(self.get('state')['tasks'][0]['status'],'done')
        from nexus.store import Store
        self.assertEqual(Store(self.temp.name).one('SELECT title FROM tasks WHERE id=?',(tid,))['title'],'Write tests')
    def test_chat_note_scopes(self):
        p=self.project();q=self.project();self.connect()
        self.post('note',{'title':'Project secret','body':'only project A information','project':p})
        self.post('note',{'title':'Project B','body':'do not disclose','project':q})
        self.post('chat',{'agent':'professor','project':p,'message':'Teach me','notes':True});self.wait()
        msgs=self.get('chat?agent=professor&project='+p);self.assertEqual([m['role'] for m in msgs],['user','assistant'])
        req=str(self.gateway.calls[-1]);self.assertIn('only project A information',req);self.assertNotIn('do not disclose',req)
        self.assertEqual(self.get('chat?agent=backend&project='+p),[])
    def test_cloud_probes_bypass_busy_engineering_queue(self):
        self.post('settings',{'provider':'hybrid','cloud_consent':True})
        active=threading.Event();release=threading.Event();barrier=threading.Barrier(2)
        def blocked():
            active.set();release.wait(10)
        self.server.nexus.enqueue("Fixture long engineering job",blocked)
        self.assertTrue(active.wait(2))
        calls=[];results=[];errors=[]
        def model(cfg,messages):
            calls.append(cfg["probe_provider"])
            barrier.wait(3);return "OK"
        self.gateway.generate=model
        def invoke(provider):
            try:results.append(self.post("model/test",{"provider":provider}))
            except Exception as e:errors.append(str(e))
        one=threading.Thread(target=invoke,args=("nvidia",));two=threading.Thread(target=invoke,args=("groq",))
        try:
            one.start();two.start();one.join(5);two.join(5)
            self.assertFalse(one.is_alive() or two.is_alive())
            self.assertFalse(errors,errors)
            self.assertEqual(sorted(calls),["groq","nvidia"])
            self.assertEqual([r["status"] for r in results],["done","done"])
            self.assertFalse(release.is_set())
        finally:release.set();one.join(5);two.join(5)
    def test_direct_probe_requires_consent(self):
        self.post('settings',{'provider':'hybrid','cloud_consent':False})
        self.code('model/test',{'provider':'nvidia'},400)
    def test_independent_cloud_chats_overlap_same_conversation_ordered(self):
        self.post('settings',{'provider':'hybrid','cloud_consent':True,'parallel_cloud':2})
        first_started=threading.Event();release=threading.Event();other_started=threading.Event();second_started=threading.Event()
        order=[]
        def generate(cfg,ms):
            prompt=ms[-1]["content"]
            if "FIRST CHAT" in prompt:
                order.append("first");first_started.set();release.wait(8);order.append("first done")
            elif "SECOND CHAT" in prompt:order.append("second");second_started.set()
            elif "OTHER AGENT" in prompt:order.append("other");other_started.set()
            return "OK"
        self.gateway.generate=generate
        try:
            a=self.post('chat',{'agent':'professor','message':'FIRST CHAT'})
            self.assertTrue(first_started.wait(3))
            b=self.post('chat',{'agent':'professor','message':'SECOND CHAT'})
            c=self.post('chat',{'agent':'backend','message':'OTHER AGENT'})
            self.assertTrue(other_started.wait(3))
            self.assertFalse(second_started.is_set())
            active=self.get('state')['chat_jobs']
            self.assertTrue(any(x["job"]==b["job"] and x["status"]=="queued" for x in active))
        finally:release.set();self.wait()
        self.assertTrue(second_started.is_set())
        self.assertLess(order.index("first done"),order.index("second"))
        self.assertEqual([x["role"] for x in self.get("chat?agent=professor&project=")],["user","assistant","user","assistant"])
    def test_cloud_project_scopes_overlap_and_conflicts_wait(self):
        self.post('settings',{'provider':'hybrid','cloud_consent':True,'parallel_cloud':2})
        n=self.server.nexus;started=threading.Event();release=threading.Event();other=threading.Event();same=threading.Event()
        def block():started.set();release.wait(8)
        try:
            n.enqueue("project A",block,scope=("project","a"))
            self.assertTrue(started.wait(3))
            n.enqueue("project A next",same.set,scope=("project","a"))
            n.enqueue("project B",other.set,scope=("project","b"))
            self.assertTrue(other.wait(3));self.assertFalse(same.is_set())
        finally:release.set();self.wait()
        self.assertTrue(same.is_set())
    def test_parallel_local_jobs_remain_serial(self):
        self.connect();self.post('settings',{'parallel_cloud':4})
        n=self.server.nexus;first=threading.Event();release=threading.Event();next_job=threading.Event()
        def block():first.set();release.wait(8)
        try:
            n.enqueue("local A",block,scope=("project","a"))
            self.assertTrue(first.wait(3));n.enqueue("local B",next_job.set,scope=("project","b"))
            self.assertFalse(next_job.wait(.2))
        finally:release.set();self.wait()
        self.assertTrue(next_job.is_set())
    def test_meeting_parallel_roles_then_coordinator(self):
        self.post('settings',{'provider':'hybrid','cloud_consent':True,'parallel_cloud':2})
        barrier=threading.Barrier(2);roles=[];coordinator=[]
        def generate(cfg,ms):
            if "Consolidate this meeting" in ms[-1]["content"]:
                coordinator.append(len(roles));return "Combined decision"
            roles.append(cfg["role"]);barrier.wait(3);return "Role contribution"
        self.gateway.generate=generate
        self.post('meeting',{'agenda':'Parallel meeting','participants':['manager','qa']});self.wait()
        self.assertEqual(sorted(roles),["manager","qa"]);self.assertEqual(coordinator,[2])
        self.assertEqual(self.get('state')['meetings'][0]['status'],'done')
    def test_model_required(self):self.code('chat',{'agent':'professor','message':'Hi'},400)
    def test_meeting_boundary(self):
        self.connect();self.code('meeting',{'agenda':'Work','participants':['qa']*5},400)
        m=self.post('meeting',{'agenda':'Plan sprint','participants':['manager','qa']});self.wait()
        meeting=self.get('state')['meetings'][0];self.assertEqual(meeting['status'],'done')
        self.assertIn('Coordinator',meeting['report']);self.assertEqual(len(self.gateway.calls),3)
    def test_planned_meeting(self):
        result=self.post('meeting',{'agenda':'Review','participants':['professor'],'scheduled':'2027-01-01T09:00'})
        self.assertTrue(result['planned']);self.assertEqual(self.get('state')['meetings'][0]['status'],'planned')
        self.connect();self.post('meeting/start',{'id':result['id']});self.wait()
        self.assertEqual(self.get('state')['meetings'][0]['status'],'done')
    def test_study_memory(self):
        result=self.post('study',{'subject':'Math','topic':'Gradient descent','rating':'learning','local_date':'2026-12-26','reflection':'Check derivative'})
        self.assertEqual(result['next_review'],'2026-12-29')
        self.assertEqual(self.get('state')['study'][0]['topic'],'Gradient descent')
    def test_approval_workflow(self):
        p=self.project();self.connect()
        self.post('proposal/draft',{'project':p,'agent':'frontend','path':'src/app.py','instruction':'Make minimal print script'});self.wait()
        row=self.get('state')['proposals'][0];self.assertEqual(row['status'],'pending');self.assertEqual(self.get('files?project='+p),[])
        self.code('proposal/decision',{'id':row['id'],'decision':'approve','confirm':'wrong'},400)
        self.post('proposal/decision',{'id':row['id'],'decision':'approve','confirm':'APPLY'})
        self.assertEqual(self.get('file?project='+p+'&path=src/app.py')['content'],"print('approved draft')\n")
        self.code('proposal/decision',{'id':row['id'],'decision':'approve','confirm':'APPLY'},400)
    def test_stale_and_backup(self):
        p=self.project()
        def proposal(content):return self.post('proposal',{'project':p,'path':'main.py','content':content})['id']
        first=proposal('a');self.post('proposal/decision',{'id':first,'decision':'approve','confirm':'APPLY'})
        second=proposal('b');third=proposal('c')
        self.post('proposal/decision',{'id':second,'decision':'approve','confirm':'APPLY'})
        self.assertEqual((pathlib.Path(self.temp.name)/'backups'/second/'previous.txt').read_text(),'a')
        self.code('proposal/decision',{'id':third,'decision':'approve','confirm':'APPLY'},400)
    def test_path_restrictions(self):
        p=self.project()
        for path in ('../bad.py','/bad.py','C:/bad.py','src/../../bad.py','.env','CON.txt','secret.json','node_modules/foo.js','file.exe'):
            self.code('proposal',{'project':p,'path':path,'content':'bad'},400)
    def test_export(self):
        p=self.project();self.post('note',{'title':'Preserve','body':'hello','project':p})
        data=urllib.request.urlopen(self.base+'export').read()
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertIn('nexus.sqlite',z.namelist());self.assertIn('Preserve',z.read('records.json').decode())
    def test_export_closes_temporary_sqlite_connections(self):
        # Keep references alive to detect open handles on every OS, not only Windows.
        import sqlite3
        from unittest.mock import patch
        original=sqlite3.connect
        opened=[]
        live=self.server.nexus.db.path.resolve()
        def track(database,*args,**kwargs):
            conn=original(database,*args,**kwargs)
            if pathlib.Path(database).resolve()!=live:opened.append(conn)
            return conn
        with patch("nexus.service.sqlite3.connect",side_effect=track):
            data=self.server.nexus.export()
        self.assertTrue(opened)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertIsNone(z.testzip())
            self.assertIn("nexus.sqlite",z.namelist())
        try:
            for conn in opened:
                with self.assertRaises(sqlite3.ProgrammingError):conn.execute("SELECT 1")
        finally:
            for conn in opened:conn.close()
    def test_input_validation(self):
        self.code('settings',{'max_tokens':99999},400);self.code('task',{'title':'','owner':'qa'},400)
        self.code('chat',{'agent':'unknown','message':'Hi'},400)
    def test_model_failure_is_visible(self):
        def broken(*a):raise ModelError('Test disconnected')
        self.server.nexus.gateway.generate=broken;self.connect()
        self.post('chat',{'agent':'professor','message':'Hello'})
        self.wait();job=self.get('state')['jobs'][0];self.assertEqual(job['status'],'error');self.assertIn('disconnected',job['detail'])
if __name__=='__main__':unittest.main()
