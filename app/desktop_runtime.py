"""Local desktop runtime, compatible extension receiver, and ephemeral dashboard sessions."""
import contextlib,hashlib,hmac,secrets,threading,time
from pathlib import Path
from capture_bridge import create_server,token_file
from workflow_engine import engine
from workspaces import Workspaces
from media_engine import Media
from fastapi import HTTPException

class DesktopRuntime:
    def __init__(self,db,master,bridge_port=8765,web_port=8787,debounce=6,poll=2):
        self.db=Path(db);self.master=master;self.bridge_port=bridge_port;self.web_port=web_port;self.debounce=debounce;self.poll=poll
        self.lock=threading.RLock();self.tickets={};self.sessions={};self.bridge=None;self.bridge_thread=None;self.workspaces=None;self.media=None;self.media_factory=Media;self.stop_callback=None
    @staticmethod
    def digest(v):return hashlib.sha256(v.encode()).hexdigest()
    def master_allowed(self,key):return isinstance(key,str) and hmac.compare_digest(key.encode(),self.master.encode())
    def accepts(self,key):
        if self.master_allowed(key):return True
        if not isinstance(key,str) or len(key)>128:return False
        with self.lock:
            expiry=self.sessions.get(self.digest(key),0)
            return expiry>time.monotonic()
    def issue(self):
        now=time.monotonic()
        with self.lock:
            self.tickets={k:v for k,v in self.tickets.items() if v>now}
            self.sessions={k:v for k,v in self.sessions.items() if v>now}
            # Bound local memory; one use and one minute per launch ticket.
            if len(self.tickets)>=32 or len(self.sessions)>=128:raise HTTPException(429,'Too many active desktop launches. Close unused sessions or restart Studio.')
            t=secrets.token_urlsafe(32);self.tickets[self.digest(t)]=now+90
        return t
    def redeem(self,t):
        with self.lock:
            expires=self.tickets.pop(self.digest(t),0)
            if expires<=time.monotonic():raise HTTPException(401,'Desktop launch link expired. Reopen the Windows shortcut.')
            s=secrets.token_urlsafe(32);self.sessions[self.digest(s)]=time.monotonic()+24*3600
        return s
    def start(self,store):
        # Same existing SQLite database, same existing extension pairing secret and ports.
        with contextlib.closing(engine.connect(self.db)) as c:c.execute('SELECT count(*) FROM observations').fetchone()
        token=token_file(self.db)
        self.workspaces=Workspaces(store,debounce=self.debounce,poll=self.poll)
        # Bind before claiming success; never terminate another application on a busy port.
        self.media=self.media_factory(store)
        def on_ingest():
            self.workspaces.wake();self.media.wake()
        self.bridge=create_server(self.db,token,self.bridge_port,on_ingest)
        try:
            self.workspaces.start();self.media.start()
            self.bridge_thread=threading.Thread(target=self.bridge.serve_forever,name='studio-extension-receiver',daemon=True)
            self.bridge_thread.start()
        except BaseException:
            self.workspaces.close();self.media.close();self.bridge.server_close();raise
    def close(self):
        if self.bridge:
            if self.bridge_thread and self.bridge_thread.is_alive():self.bridge.shutdown()
            self.bridge.server_close()
        if self.workspaces:self.workspaces.close()
        if self.media:self.media.close()
        with self.lock:self.tickets.clear();self.sessions.clear()
    def settings(self):
        return {'receiver_running':bool(self.bridge_thread and self.bridge_thread.is_alive()),
                'receiver_url':f'http://127.0.0.1:{self.bridge_port}','database_path':str(self.db),
                'automatic_research':True}
    def reveal_pairing(self):
        if not self.bridge:raise HTTPException(503,'Extension receiver is not running.')
        return token_file(self.db)
