"""Persistent local queue and one background worker. No credentials echoed to API logs."""
import contextlib
import datetime as dt
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

ROOT=Path(__file__).resolve().parent
ID=re.compile(r'^[0-9a-f]{32}$')
TERMINAL={'completed','completed_with_warnings','failed','cancelled','interrupted'}
MAX_QUEUE=8

def now():return dt.datetime.now(dt.timezone.utc).isoformat()
def decode(row):return dict(row) if row else None
def key_file(root):
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    path=root/'api_key.txt'
    try:
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w',encoding='utf-8') as f:f.write(secrets.token_urlsafe(32))
    except FileExistsError:pass
    key=path.read_text(encoding='utf-8').strip()
    if not re.fullmatch('[A-Za-z0-9_-]{32,128}',key):raise ValueError('Invalid backend API key file.')
    return key

class Busy(Exception):pass
class Missing(Exception):pass
class Conflict(Exception):pass

class Store:
    def __init__(self,state,db,runner=None):
        self.root=Path(state).resolve();self.root.mkdir(parents=True,exist_ok=True)
        self.db=Path(db).resolve()
        self.state_db=self.root/'backend_jobs.sqlite'
        self.upload_dir=self.root/'uploads';self.upload_dir.mkdir(exist_ok=True)
        self.run_dir=self.root/'runs';self.run_dir.mkdir(exist_ok=True)
        self.runner=Path(runner or ROOT/'run_child.py').resolve()
        self.signal=threading.Event();self.stopping=threading.Event()
        self.process_lock=threading.RLock();self.process=None;self.active_id=None
        self.thread=None;self.lock_handle=None

    @contextlib.contextmanager
    def conn(self):
        con=sqlite3.connect(self.state_db,timeout=15)
        con.row_factory=sqlite3.Row
        try:
            with con:yield con
        finally:con.close()

    def initialize(self):
        with self.conn() as c:
            c.execute('PRAGMA journal_mode=WAL')
            c.executescript("""CREATE TABLE IF NOT EXISTS jobs(
            id TEXT PRIMARY KEY, status TEXT NOT NULL, created_at TEXT NOT NULL,
            started_at TEXT, finished_at TEXT, request_json TEXT NOT NULL,
            cancel_requested INTEGER NOT NULL DEFAULT 0, message TEXT NOT NULL DEFAULT '',
            exit_code INTEGER
            );
            CREATE TABLE IF NOT EXISTS job_events(
            seq INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL,
            created_at TEXT NOT NULL, message TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS job_event_id ON job_events(job_id,seq);
            CREATE TABLE IF NOT EXISTS uploads(
            id TEXT PRIMARY KEY, kind TEXT NOT NULL, suffix TEXT NOT NULL,
            size INTEGER NOT NULL, created_at TEXT NOT NULL);""")

    def _lock(self):
        self.lock_handle=open(self.root/'worker.lock','a+b')
        try:
            if os.name=='nt':
                import msvcrt
                self.lock_handle.seek(0,os.SEEK_END)
                if self.lock_handle.tell()==0:self.lock_handle.write(b'0');self.lock_handle.flush()
                self.lock_handle.seek(0);msvcrt.locking(self.lock_handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(self.lock_handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc:
            self.lock_handle.close();self.lock_handle=None
            raise RuntimeError('Another backend already owns this local job database.') from exc

    def start(self):
        self._lock()
        try:
            self.initialize()
            with self.conn() as c:
                c.execute("""UPDATE jobs SET status='interrupted',finished_at=?,message='Backend restarted; re-submit if needed. Any saved report is preserved.' WHERE status IN ('queued','running')""",(now(),))
            self.stopping.clear();self.signal.clear()
            self.thread=threading.Thread(target=self._loop,name='web2sheet-worker',daemon=True)
            self.thread.start()
        except Exception:
            self.lock_handle.close();self.lock_handle=None
            raise

    def stop(self):
        self.stopping.set();self.signal.set()
        with self.process_lock:
            self._terminate()
        if self.thread:self.thread.join(timeout=12)
        if self.thread and self.thread.is_alive():
            # Keep the lock until process exit; don't permit another worker.
            return
        with self.conn() as c:
            c.execute("UPDATE jobs SET status='interrupted',finished_at=?,message='Backend stopped before execution.' WHERE status='queued'",(now(),))
        if self.lock_handle:self.lock_handle.close();self.lock_handle=None

    def ready(self):
        if not self.db.is_file():return False
        try:
            with contextlib.closing(sqlite3.connect(self.db.as_uri()+'?mode=ro',uri=True,timeout=3)) as c:
                return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='observations'").fetchone())
        except sqlite3.Error:return False

    def _valid_id(self,value):
        if not isinstance(value,str) or not ID.fullmatch(value):raise Missing('Unknown ID.')
        return value

    def get(self,jid):
        self._valid_id(jid)
        with self.conn() as c:
            row=c.execute("SELECT * FROM jobs WHERE id=?",(jid,)).fetchone()
        if not row:raise Missing('Research job not found.')
        return decode(row)

    def events(self,jid):
        with self.conn() as c:
            rows=c.execute("SELECT created_at,message FROM job_events WHERE job_id=? ORDER BY seq DESC LIMIT 30",(jid,)).fetchall()
        return [decode(r) for r in reversed(rows)]

    def _message(self,jid,message):
        message=str(message).strip()[:500]
        if message.startswith('Base report ready:'):message='Base report saved; optional model steps may continue.'
        if message.startswith('Complete. Report:'):message='Workflow finished; report saved.'
        # Remove configured provider credentials if an underlying network error echoes them.
        for name in ('REDDIT_ACCESS_TOKEN','SEARXNG_URL'):
            secret=os.getenv(name,'')
            if len(secret)>4:message=message.replace(secret,'[configured source]')
        with self.conn() as c:
            c.execute("INSERT INTO job_events(job_id,created_at,message) VALUES(?,?,?)",(jid,now(),message))
            c.execute("DELETE FROM job_events WHERE job_id=? AND seq NOT IN (SELECT seq FROM job_events WHERE job_id=? ORDER BY seq DESC LIMIT 100)",(jid,jid))
            c.execute("UPDATE jobs SET message=? WHERE id=?",(message,jid))

    def get_upload(self,upload_id,c=None):
        self._valid_id(upload_id)
        if c is None:
            with self.conn() as conn:return self.get_upload(upload_id,conn)
        row=c.execute("SELECT * FROM uploads WHERE id=?",(upload_id,)).fetchone()
        if not row:raise Missing('Upload not found.')
        obj=decode(row)
        path=(self.upload_dir/(upload_id+obj['suffix'])).resolve()
        if path.parent!=self.upload_dir.resolve() or not path.is_file():raise Missing('Upload file not found.')
        return obj,path

    def add_upload(self,uid,kind,suffix,size):
        with self.conn() as c:c.execute("INSERT INTO uploads VALUES (?,?,?,?,?)",(uid,kind,suffix,size,now()))
        obj,_=self.get_upload(uid)
        return obj

    def delete_upload(self,uid):
        with self.conn() as c:
            c.execute('BEGIN IMMEDIATE')
            obj,path=self.get_upload(uid,c)
            refs=[json.loads(row[0]) for row in c.execute("SELECT request_json FROM jobs WHERE status IN ('queued','running')")]
            if any(uid in [r.get(k) for k in ('ad_upload','research_upload','trends_upload','media_upload')] for r in refs):
                raise Conflict('The upload is used by a queued or running job.')
            c.execute("DELETE FROM uploads WHERE id=?",(uid,))
            path.unlink(missing_ok=True)

    def add(self,req):
        if not self.ready():raise Conflict('Existing Web2Sheet research.sqlite is missing or incompatible. Start the SQLite engine first.')
        with self.conn() as c:
            c.execute('BEGIN IMMEDIATE')
            if c.execute("SELECT count(*) FROM jobs WHERE status='queued'").fetchone()[0]>=MAX_QUEUE:
                raise Busy('Research queue is full. Wait or cancel a queued job.')
            for k,kind in [('ad_upload','ads'),('research_upload','research'),('trends_upload','trends'),('media_upload','media')]:
                if req.get(k):
                    obj,_=self.get_upload(req[k],c)
                    if obj['kind']!=kind:raise Conflict('Upload kind does not match '+k+'.')
            jid=uuid.uuid4().hex;stamp=now()
            c.execute("INSERT INTO jobs(id,status,created_at,request_json,message) VALUES(?,?,?,?,?)",
                      (jid,'queued',stamp,json.dumps(req,ensure_ascii=False),'Waiting for the background worker.'))
        self.signal.set()
        return jid

    def list(self,limit=50,offset=0):
        with self.conn() as c:
            rows=c.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT ? OFFSET ?",(limit,offset)).fetchall()
            count=c.execute("SELECT count(*) FROM jobs").fetchone()[0]
        return [decode(r) for r in rows],count

    def _claim(self):
        with self.conn() as c:
            c.execute('BEGIN IMMEDIATE')
            row=c.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
            if not row:return None
            c.execute("UPDATE jobs SET status='running',started_at=?,message='Starting workflow.' WHERE id=?",(now(),row['id']))
            return decode(row)

    def _terminate(self):
        if self.process is not None and self.process.poll() is None:
            try:self.process.terminate()
            except OSError:pass

    def cancel(self,jid):
        self._valid_id(jid)
        with self.conn() as c:
            c.execute('BEGIN IMMEDIATE')
            row=c.execute("SELECT status FROM jobs WHERE id=?",(jid,)).fetchone()
            if not row:raise Missing('Research job not found.')
            if row['status'] in TERMINAL:return self.get(jid)
            if row['status']=='queued':
                c.execute("UPDATE jobs SET status='cancelled',cancel_requested=1,finished_at=?,message='Cancelled before execution.' WHERE id=?",(now(),jid))
            else:
                c.execute("UPDATE jobs SET cancel_requested=1,message='Cancellation requested.' WHERE id=?",(jid,))
        with self.process_lock:
            if self.active_id==jid:self._terminate()
        return self.get(jid)

    def artifact_root(self,jid):
        self._valid_id(jid)
        base=(self.run_dir/jid).resolve()
        if base.parent!=self.run_dir.resolve() or not base.is_dir():return None
        roots=[]
        for p in base.glob('*/*/index.html'):
            resolved=p.resolve()
            if base in resolved.parents and resolved.is_file():roots.append(resolved.parent)
        return max(roots,key=lambda x:x.name) if roots else None

    def artifact(self,jid,rel):
        root=self.artifact_root(jid)
        if root is None:raise Conflict('No base report is ready for this research job.')
        path=(root/rel).resolve()
        if root not in path.parents or not path.is_file():raise Missing('This report section is not ready.')
        try:return json.loads(path.read_text(encoding='utf-8'))
        except (OSError,json.JSONDecodeError) as exc:raise Conflict('Report is being saved; retry shortly.') from exc

    def public(self,row,with_events=False):
        req=json.loads(row['request_json'])
        result={k:row[k] for k in ('id','status','created_at','started_at','finished_at','message','exit_code')}
        result.update(query=req['query'],country=req['country'],ai=req.get('ai',False),agent=req.get('agent',False),live=req.get('live',False),
                      cancel_requested=bool(row['cancel_requested']),report_ready=self.artifact_root(row['id']) is not None)
        if with_events:result['events']=self.events(row['id'])
        if result['report_ready']:
            try:
                summary=self.artifact(row['id'],'workflow_summary.json')
                result['summary']={k:summary.get(k) for k in ('unique_ads','visual_reviews','ai_available','stages')}
            except (Missing,Conflict):pass
        return result

    def _config(self,row):
        req=json.loads(row['request_json']);out=self.run_dir/row['id'];out.mkdir(exist_ok=True)
        args={k:req.get(k) for k in ('query','country','period','seconds','live','ai','brand','feature','offer','verified','synonyms','ad_id')}
        args.update(db=str(self.db),out=str(out),cloud_text_ok=bool(req.get('cloud_text_ok')),cloud_media_ok=bool(req.get('cloud_media_ok')),agent=bool(req.get('agent')))
        for k,arg in [('ad_upload','ad_export'),('research_upload','research_json'),('trends_upload','trends_csv'),('media_upload','media_file')]:
            args[arg]=str(self.get_upload(req[k])[1]) if req.get(k) else None
        f=out/'worker_request.json'
        f.write_text(json.dumps(args,ensure_ascii=False),encoding='utf-8')
        return f

    def _finish(self,jid,code,error=None):
        row=self.get(jid)
        if row['cancel_requested']:status='cancelled';msg='Cancelled. Previously stored evidence and completed reports are retained.'
        elif self.stopping.is_set():status='interrupted';msg='Backend stopped during this workflow.'
        elif code!=0:status='failed';msg=error or 'Workflow failed. Check progress messages; any existing report is retained.'
        else:
            status='completed';msg='Research report ready.'
            try:
                summ=self.artifact(jid,'workflow_summary.json')
                if any(str(v.get('status','')).lower() in ('failed','partial','error') for v in summ.get('stages',[])):
                    status='completed_with_warnings';msg='Report ready; one or more optional stages failed or were incomplete.'
            except (Missing,Conflict):
                status='failed';msg='Worker exited without a readable report.'
        with self.conn() as c:
            # Recheck cancellation within the write transaction, to handle a request during finalization.
            c.execute('BEGIN IMMEDIATE')
            latest=c.execute("SELECT cancel_requested FROM jobs WHERE id=?",(jid,)).fetchone()[0]
            if latest:status='cancelled';msg='Cancelled; any saved report is retained.'
            c.execute("UPDATE jobs SET status=?,finished_at=?,message=?,exit_code=? WHERE id=?",(status,now(),msg,code,jid))

    def _execute(self,row):
        jid=row['id'];code=1
        try:
            path=self._config(row)
            with self.process_lock:
                self.active_id=jid
                if self.stopping.is_set() or self.get(jid)['cancel_requested']:
                    self._finish(jid,130);return
                env=dict(os.environ,PYTHONUTF8='1',PYTHONIOENCODING='utf-8',PYTHONDONTWRITEBYTECODE='1')
                self.process=subprocess.Popen([sys.executable,'-u',str(self.runner),str(path)],stdout=subprocess.PIPE,
                     stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',env=env,cwd=str(ROOT),creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                proc=self.process
            with proc.stdout:
                for line in proc.stdout:self._message(jid,line)
            code=proc.wait()
            self._finish(jid,code)
        except Exception as exc:
            self._message(jid,'Worker error: '+type(exc).__name__)
            self._finish(jid,code,'Unable to start or complete research. Check job inputs.')
        finally:
            with self.process_lock:
                self._terminate();self.process=None;self.active_id=None

    def _loop(self):
        while not self.stopping.is_set():
            row=self._claim()
            if row:
                self._execute(row)
            else:
                self.signal.wait(0.5);self.signal.clear()
