"""AI Orchestrator — loopback-only personal workspace. Standard Python, no required pip packages."""
import argparse, json, pathlib, secrets, threading, webbrowser, urllib.parse, mimetypes, os
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from nexus.service import Nexus
from nexus.instance import InstanceLock

ROOT=pathlib.Path(__file__).resolve().parent
def make_server(data,port=8765,gateway=None):
    lease=InstanceLock(data)
    try:app=Nexus(data,gateway)
    except Exception:lease.close();raise
    token=secrets.token_urlsafe(32)
    class Handler(BaseHTTPRequestHandler):
        server_version="AI Orchestrator"
        def log_message(self,fmt,*args):pass
        def send(self,status,data,content_type="application/json; charset=utf-8",extra=None):
            if isinstance(data,(dict,list)):data=json.dumps(data,ensure_ascii=False).encode()
            elif isinstance(data,str):data=data.encode()
            self.send_response(status);self.send_header("Content-Type",content_type);self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff");self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            for k,v in (extra or {}).items():self.send_header(k,v)
            self.end_headers();self.wfile.write(data)
        def verify(self,write=False):
            valid={f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"}
            if self.headers.get("Host") not in valid:return False
            if self.headers.get("Origin") and self.headers["Origin"] not in {"http://"+v for v in valid}:return False
            return not write or secrets.compare_digest(self.headers.get("X-Nexus-Token",""),token)
        def do_GET(self):
            if not self.verify():return self.send(403,{"error":"Loopback host only."})
            parsed=urllib.parse.urlparse(self.path);path=parsed.path;q={k:v[-1] for k,v in urllib.parse.parse_qs(parsed.query,keep_blank_values=True).items()}
            try:
                if path=="/api/state":return self.send(200,{**app.state(),"token":token})
                if path=="/api/export":return self.send(200,app.export(),"application/zip",{"Content-Disposition":"attachment; filename=nexus-backup.zip"})
                if path=="/api/release/package":return self.send(200,app.governance.package(q.get("id")),"application/zip",{"Content-Disposition":"attachment; filename=nexus-release.zip"})
                if path=="/api/run/export":return self.send(200,app.engineering.export(q.get("id")),"application/zip",{"Content-Disposition":"attachment; filename=nexus-run.zip"})
                if path=="/api/project/export":return self.send(200,app.project_export(q.get("project")),"application/zip",{"Content-Disposition":"attachment; filename=nexus-project.zip"})
                if path=="/api/git/bundle":return self.send(200,app.git.bundle(q.get("project")),"application/octet-stream",{"Content-Disposition":"attachment; filename=nexus-project.bundle"})
                if path.startswith("/api/"):return self.send(200,app.get(path,q))
                files={"/":"index.html","/app.js":"app.js","/style.css":"style.css","/mark.svg":"mark.svg"}
                if path not in files:return self.send(404,{"error":"Not found."})
                f=ROOT/"web"/files[path];return self.send(200,f.read_bytes(),mimetypes.guess_type(f.name)[0] or "text/plain")
            except KeyError:return self.send(404,{"error":"Not found."})
            except (ValueError,OSError) as e:return self.send(400,{"error":str(e)})
            except Exception:return self.send(500,{"error":"Unexpected local error. Check the server console."})
        def do_POST(self):
            if not self.verify(True):return self.send(403,{"error":"Invalid local session. Reload the page."})
            try:
                if not self.headers.get("Content-Type","").startswith("application/json"):raise ValueError("Expected JSON.")
                length=int(self.headers.get("Content-Length","0"))
                request_path=urllib.parse.urlparse(self.path).path
                limit=8_000_000 if request_path=="/api/project/import" else 2_200_000 if request_path=="/api/voice/transcribe" else 350_000
                if not 0<length<=limit:raise ValueError("Request is empty or too large.")
                data=json.loads(self.rfile.read(length))
                return self.send(200,app.post(urllib.parse.urlparse(self.path).path,data))
            except KeyError:return self.send(404,{"error":"Not found."})
            except (ValueError,TypeError,OSError) as e:return self.send(400,{"error":str(e)})
            except Exception as e:
                print("Request failed:",type(e).__name__,str(e)[:300])
                return self.send(500,{"error":"Unexpected local error."})
    class LocalServer(ThreadingHTTPServer):
        def server_close(self):
            app.scheduler_stop.set();app.queue.close()
            try:super().server_close()
            finally:lease.close()
    try:server=LocalServer(("127.0.0.1",port),Handler)
    except Exception:lease.close();raise
    server.nexus=app;app.start_scheduler()
    return server

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--port",type=int,default=8765);p.add_argument("--data",default=str(ROOT/"data"));p.add_argument("--no-browser",action="store_true")
    args=p.parse_args();server=make_server(args.data,args.port);url=f"http://127.0.0.1:{server.server_port}/"
    print("AI Orchestrator is running locally at "+url+"\nPress Ctrl+C to stop. Local-first; cloud requests only when explicitly enabled.")
    if not args.no_browser:threading.Timer(.6,lambda:webbrowser.open(url)).start()
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
