"""Authenticated loopback-only bridge for Chrome. No external requests or paid APIs."""
import argparse
import hmac
import json
import os
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from workflow_engine import engine

MAX_BODY=8*1024*1024
def token_file(db):
    file=Path(db).parent/"pairing_token.txt"
    file.parent.mkdir(parents=True,exist_ok=True)
    try:
        fd=os.open(file,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,"w") as out:out.write(secrets.token_urlsafe(32))
    except FileExistsError:pass
    token=file.read_text().strip()
    if len(token)<32:raise ValueError("Pairing token file invalid; restore or regenerate it.")
    return token
def create_server(db,token,port=8765,on_ingest=None):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup();self.connection.settimeout(20)
        def log_message(self,fmt,*args):pass # do not log request data or credentials
        def host_ok(self):return self.headers.get("Host")==f"127.0.0.1:{self.server.server_port}"
        def auth(self):return self.host_ok() and hmac.compare_digest(self.headers.get("Authorization","").encode(),("Bearer "+token).encode())
        def send_json(self,code,data):
            payload=json.dumps(data,ensure_ascii=False,allow_nan=False).encode()
            self.send_response(code)
            self.send_header("Content-Type","application/json; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Length",str(len(payload)))
            # Extension origins only. A secret is still required for all data access.
            origin=self.headers.get("Origin","")
            if origin.startswith("chrome-extension://") and len(origin)==51 and all(c in "abcdefghijklmnop" for c in origin[19:]):
                self.send_header("Access-Control-Allow-Origin",origin)
                self.send_header("Vary","Origin")
            self.end_headers()
            self.wfile.write(payload)
        def do_GET(self):
            if not self.auth():return self.send_json(401,{"error":"Pairing required."})
            if self.path=="/health":return self.send_json(200,{"ok":True,**engine.summary(db)})
            if self.path=="/ads":return self.send_json(200,{"ads":engine.latest(db)})
            if self.path=="/history":return self.send_json(200,{"observations":engine.history(db)})
            return self.send_json(404,{"error":"Unknown endpoint."})
        def do_POST(self):
            if not self.auth():return self.send_json(401,{"error":"Pairing required."})
            if self.path!="/ingest":return self.send_json(404,{"error":"Unknown endpoint."})
            try:
                size=int(self.headers.get("Content-Length","0"))
                if not 0<size<=MAX_BODY:return self.send_json(413,{"error":"Invalid or oversized payload."})
                body=json.loads(self.rfile.read(size))
                result=engine.ingest(db,body.get("rows") if isinstance(body,dict) else None)
                if on_ingest and result.get("new_observations"):
                    on_ingest()
                return self.send_json(200,{"ok":True,**result})
            except (ValueError,TypeError,OverflowError) as exc:return self.send_json(400,{"error":str(exc)[:300]})
            except Exception:return self.send_json(500,{"error":"Database write failed. Check local database and retry."})
        def do_OPTIONS(self):
            origin=self.headers.get("Origin","")
            if not self.host_ok() or not origin.startswith("chrome-extension://") or len(origin)!=51 or not all(c in "abcdefghijklmnop" for c in origin[19:]):
                return self.send_json(403,{"error":"Origin not permitted."})
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin",origin)
            self.send_header("Access-Control-Allow-Methods","GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers","Authorization, Content-Type")
            self.send_header("Vary","Origin")
            self.end_headers()
    return ThreadingHTTPServer(("127.0.0.1",port),Handler)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--db",default=str(engine.DEFAULT_DB));a=p.parse_args()
    token=token_file(a.db);engine.summary(a.db)
    server=create_server(a.db,token)
    print("\nWeb2Sheet local database is running at http://127.0.0.1:8765")
    print("Pairing code (copy into Web2Sheet > Local database):\n"+token)
    print("Database: "+str(Path(a.db).resolve()))
    print("Keep this window open while scanning. Ctrl+C stops the bridge.\n",flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
