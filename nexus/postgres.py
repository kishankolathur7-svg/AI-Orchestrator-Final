"""PostgreSQL backend for the existing workspace record model.

No user-supplied SQL identifiers; one schema per workspace. Database connections
are private to the backend. The production service is deliberately single-instance.
"""
import pathlib
import re
import json
import atexit
import threading
from contextlib import contextmanager
from .store import Store, SCHEMA, DEFAULTS

class Row(dict):
    def __getitem__(self, key):
        if isinstance(key, int): return list(self.values())[key]
        return super().__getitem__(key)

def row_factory(cursor):
    names = [col.name for col in cursor.description] if cursor.description else []
    return lambda values: Row((name, value) for name, value in zip(names, values) if name != "rowid")

_pools={}
_pool_lock=threading.Lock()

def connection_pool(url):
    from psycopg_pool import ConnectionPool
    with _pool_lock:
        if url not in _pools:
            pool=ConnectionPool(conninfo=url,kwargs={"connect_timeout":10,"row_factory":row_factory},min_size=1,max_size=8,timeout=15,open=False)
            try:pool.open(wait=True,timeout=15)
            except Exception:pool.close();raise
            _pools[url]=pool
        return _pools[url]

def close_pools():
    with _pool_lock:
        for pool in _pools.values():pool.close()
        _pools.clear()

atexit.register(close_pools)

def translate(query):
    query = query.strip().rstrip(";")
    query = query.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
    # SQLite implicit rowid is used only for chronological tie-breaking.
    if re.match(r"CREATE TABLE IF NOT EXISTS ", query, re.I) and re.search(r"\bid TEXT PRIMARY KEY\b", query, re.I):
        query = query[:-1] + ", rowid BIGSERIAL)"
    return query.replace("?", "%s")

class Connection:
    def __init__(self, conn, schema):
        self.raw = conn
        self.schema = schema
    def execute(self, query, args=()):
        if query.strip().upper() == "BEGIN IMMEDIATE":
            return self.raw.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (self.schema,))
        sql = translate(query)
        return self.raw.execute(sql, args) if args else self.raw.execute(sql)
    def executemany(self, query, args):
        with self.raw.cursor() as cursor:cursor.executemany(translate(query),args)
    def executescript(self, script):
        # Only internally defined, parameter-free schema statements reach this
        # method. PostgreSQL executes them in order in this transaction.
        statements=[translate(s) for s in script.split(";") if s.strip()]
        if statements:self.raw.execute("; ".join(statements),prepare=False)

class PostgresStore(Store):
    postgres = True
    def __init__(self, root, url, schema, initialize=True):
        if not re.fullmatch(r"nexus_(?:auth|u_[a-f0-9]{32}|test_[a-f0-9]{32})", schema):
            raise ValueError("Invalid database schema.")
        self.root = pathlib.Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "postgres-not-a-local-database"
        self.url, self.schema = url, schema
        from psycopg import sql
        self.pool=connection_pool(url)
        with self.pool.connection() as c:
            c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (schema,))
            c.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
        if initialize:
            with self.conn() as c:
                c.execute("BEGIN IMMEDIATE")
                c.executescript(SCHEMA)
                c.executemany("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO NOTHING",
                              [(key,json.dumps(value)) for key,value in DEFAULTS.items()])
                c.execute("UPDATE jobs SET status='error',detail='Interrupted by restart; retry manually.' WHERE status IN ('queued','running')")
                c.execute("UPDATE meetings SET status='interrupted' WHERE status IN ('queued','running')")
    def read_batch(self,queries):
        # Send the independent reads without waiting for each response.
        # Preserve row_factory, original SQL, ordering, and parameter binding.
        # No global search_path or cached credentials are introduced.
        import psycopg
        if not getattr(psycopg,"capabilities",None) or not psycopg.capabilities.has_pipeline():
            return super().read_batch(queries)
        with self.conn() as c:
            with c.raw.pipeline():
                cursors={key:c.execute(sql,args) for key,(sql,args) in queries.items()}
            return {key:[dict(row) for row in cur.fetchall()] for key,cur in cursors.items()}

    @contextmanager
    def conn(self):
        with self.pool.connection() as c:
            # One round trip rather than three. Settings remain LOCAL to this
            # transaction so a reused connection cannot leak tenant context.
            c.execute("SELECT set_config('search_path',%s,true),"
                      "set_config('statement_timeout','30s',true),"
                      "set_config('lock_timeout','15s',true)",
                      (self.schema+", pg_catalog",))
            yield Connection(c,self.schema)
