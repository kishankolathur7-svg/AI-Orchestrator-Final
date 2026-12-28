"""Local/operator helper: privately load hosted configuration without displaying secrets."""
import argparse,os,pathlib,urllib.parse,sys
from nexus.providers import read_env
from nexus.accounts import Accounts,user_name
from server import Config,create_app
def load(path):
    file=pathlib.Path(path)
    if not file.is_file():raise ValueError("Create .env.production from .env.production.example first.")
    values=read_env(file)
    for k in ("DATABASE_URL","NEXUS_ENCRYPTION_KEY","NEXUS_PUBLIC_ORIGIN","NEXUS_DEV_MODE","NEXUS_DATA_DIR","PORT"):
        if k in values:os.environ[k]=values[k]
    # Neon is a publicly trusted TLS endpoint. On Windows, replace only the
    # legacy example CA path (not an operator's explicit custom certificate).
    url=os.environ.get("DATABASE_URL","")
    if url:
        import certifi
        u=urllib.parse.urlsplit(url);q=urllib.parse.parse_qsl(u.query,keep_blank_values=True)
        params=dict(q)
        if u.hostname and u.hostname.endswith(".neon.tech") and (not params.get("sslrootcert") or params.get("sslrootcert")=="/data/supabase-ca.crt"):
            params["sslmode"]="verify-full";params["sslrootcert"]=certifi.where()
            os.environ["DATABASE_URL"]=urllib.parse.urlunsplit((u.scheme,u.netloc,u.path,urllib.parse.urlencode(params),u.fragment))
    return Config.from_env()

def main():
    import getpass
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["check","serve","create","create-admin","promote","revoke"])
    parser.add_argument("username",nargs="?");parser.add_argument("--env-file",default=".env.production")
    args=parser.parse_args()
    try:
        cfg=load(args.env_file)
        if args.action=="check":
            if not cfg.url:print("Local SQLite development mode; no Neon connection configured.");return
            import psycopg
            with psycopg.connect(cfg.url,connect_timeout=10) as c:
                name=c.execute("SELECT current_database()").fetchone()[0]
                tls=c.execute("SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()").fetchone()
                if not tls or not tls[0]:raise ValueError("Database connection is not secured with TLS.")
                print("PostgreSQL connection successful. TLS confirmed. Database:",name)
            return
        if args.action=="serve":
            import uvicorn
            uvicorn.run(create_app(cfg),host="127.0.0.1" if cfg.dev else "0.0.0.0",port=int(os.getenv("PORT","8000")),workers=1,proxy_headers=False,limit_concurrency=80)
            return
        if not args.username:raise ValueError("Supply an account username.")
        accounts=Accounts(cfg.root,cfg.url,cfg.key);name=user_name(args.username)
        if args.action=="promote":accounts.promote(name);print("Administrator enabled. Sign in again.")
        elif args.action=="revoke":accounts.revoke(name);print("Sessions revoked.")
        else:
            password=getpass.getpass("Password (12+ characters): ")
            if password!=getpass.getpass("Confirm password: "):raise ValueError("Passwords differ.")
            accounts.create(name,password,admin=args.action=="create-admin");print("Account created.")
    except ValueError as e:
        print("Configuration or account error:",str(e),file=sys.stderr);raise SystemExit(1)
    except Exception as e:
        # A driver error may include a credential or connection URL. Do not dump it.
        print("Operation failed:",type(e).__name__,". Check your configuration and database access.",file=sys.stderr);raise SystemExit(1)
if __name__=="__main__":main()
