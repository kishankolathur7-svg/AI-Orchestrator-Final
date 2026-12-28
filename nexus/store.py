import sqlite3, json, datetime, pathlib, threading, uuid
from contextlib import contextmanager

def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
def uid(): return uuid.uuid4().hex
SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY,name TEXT NOT NULL,brief TEXT NOT NULL,created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,title TEXT NOT NULL,owner TEXT NOT NULL,project TEXT NOT NULL, due TEXT NOT NULL, priority TEXT NOT NULL,status TEXT NOT NULL,created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notes(id TEXT PRIMARY KEY,title TEXT NOT NULL,body TEXT NOT NULL,project TEXT NOT NULL,created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY,agent TEXT NOT NULL,project TEXT NOT NULL,role TEXT NOT NULL,body TEXT NOT NULL,created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS meetings(id TEXT PRIMARY KEY,project TEXT NOT NULL,agenda TEXT NOT NULL,participants TEXT NOT NULL,status TEXT NOT NULL,report TEXT NOT NULL,created TEXT NOT NULL,scheduled TEXT NOT NULL DEFAULT '',auto_start INTEGER NOT NULL DEFAULT 0,include_notes INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS study(id TEXT PRIMARY KEY,subject TEXT NOT NULL,topic TEXT NOT NULL,rating TEXT NOT NULL,reflection TEXT NOT NULL,next_review TEXT NOT NULL,created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS proposals(id TEXT PRIMARY KEY,project TEXT NOT NULL,agent TEXT NOT NULL,path TEXT NOT NULL,content TEXT NOT NULL,old_hash TEXT NOT NULL,status TEXT NOT NULL,created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,kind TEXT NOT NULL,status TEXT NOT NULL,detail TEXT NOT NULL,created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS activity(id TEXT PRIMARY KEY,kind TEXT NOT NULL,detail TEXT NOT NULL,created TEXT NOT NULL);
"""
DEFAULTS={"provider":"none","model":"qwen3:4b","model_path":"","device":"CPU","max_tokens":768,"name":"Venkey","theme":"light","coding_model":"","review_model":"","asr_model_path":"","voice_language":"en","cloud_consent":False,"cloud_daily_limit":60,"provider_order":"groq,nvidia,gemini,openrouter,cerebras,remote,openvino,ollama","local_ollama":False,"parallel_cloud":1,"cloud_output_tokens":8192,"cloud_timeout":180,"cloud_retries":1,"cloud_preflight":False}
class Store:
    def __init__(self,root):
        self.root=pathlib.Path(root); self.root.mkdir(parents=True,exist_ok=True)
        self.path=self.root/"nexus.sqlite"
        with self.conn() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)
            if "scheduled" not in {r[1] for r in c.execute("PRAGMA table_info(meetings)")}: c.execute("ALTER TABLE meetings ADD COLUMN scheduled TEXT NOT NULL DEFAULT ''")
            for col in ("auto_start","include_notes"):
                if col not in {r[1] for r in c.execute("PRAGMA table_info(meetings)")}:c.execute("ALTER TABLE meetings ADD COLUMN "+col+" INTEGER NOT NULL DEFAULT 0")
            for k,v in DEFAULTS.items(): c.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO NOTHING",(k,json.dumps(v)))
            c.execute("UPDATE settings SET value=? WHERE key='theme'",(json.dumps("light"),))
            c.execute("UPDATE jobs SET status='error',detail='Interrupted by restart; retry manually.' WHERE status IN ('queued','running')")
            c.execute("UPDATE meetings SET status='interrupted' WHERE status IN ('queued','running')")
    @contextmanager
    def conn(self):
        c=sqlite3.connect(self.path,timeout=15); c.row_factory=sqlite3.Row
        c.execute("PRAGMA busy_timeout=15000")
        try:
            yield c; c.commit()
        except: c.rollback(); raise
        finally: c.close()
    def rows(self,query,args=()):
        with self.conn() as c: return [dict(r) for r in c.execute(query,args)]
    def read_batch(self, queries):
        """Read independent, internal SELECT statements using one connection."""
        with self.conn() as c:
            return {key:[dict(r) for r in c.execute(sql,args)] for key,(sql,args) in queries.items()}
    def one(self,query,args=()):
        rows=self.rows(query,args); return rows[0] if rows else None
    def run(self,query,args=()):
        with self.conn() as c: c.execute(query,args)
    def settings(self): return {r["key"]:json.loads(r["value"]) for r in self.rows("SELECT * FROM settings")}
    def update_settings(self,values):
        with self.conn() as c:
            c.executemany("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                          [(k,json.dumps(v)) for k,v in values.items()])
    def activity(self,kind,detail): self.run("INSERT INTO activity VALUES(?,?,?,?)",(uid(),kind,detail,now()))
    def add_message(self,agent,project,role,body):
        self.run("INSERT INTO messages VALUES(?,?,?,?,?,?)",(uid(),agent,project,role,body,now()))
    def latest(self,table,limit=200):
        assert table in {"projects","tasks","notes","meetings","proposals","jobs","activity","study"}
        return self.rows(f"SELECT * FROM {table} ORDER BY created DESC,rowid DESC LIMIT ?",(limit,))
