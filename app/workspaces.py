"""Persistent product discovery and debounced, single-worker automatic research."""
import contextlib, hashlib, json, sqlite3, threading, time, uuid
from collections import OrderedDict
from pathlib import Path
from jobs import now, TERMINAL
from workflow_engine import scope_assignments as scopes

class Workspaces:
    def __init__(self,store,debounce=6,poll=2):
        self.store=store;self.db=store.db;self.debounce=debounce;self.poll=poll
        self.stop_event=threading.Event();self.wake_event=threading.Event();self.lock=threading.RLock()
        self.cached={};self.unassigned=[];self.changed={};self.error=None;self.thread=None
    def initialize(self):
        scopes.initialize(self.db)
        with self.store.conn() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS studio_auto_jobs(
                workspace_key TEXT PRIMARY KEY, revision TEXT NOT NULL,
                job_id TEXT NOT NULL, queued_at TEXT NOT NULL)""")
    def start(self):
        self.initialize();self.thread=threading.Thread(target=self.loop,name='studio-workspaces',daemon=True);self.thread.start()
    def close(self):
        self.stop_event.set();self.wake_event.set()
        if self.thread:self.thread.join(5)
    def wake(self):self.wake_event.set()
    def scan(self,conn):
        assigned=scopes.load(conn);groups={};missing={}
        for source,ident,stamp,digest,q,c,advertiser,url in conn.execute("""SELECT source,id,captured_at,evidence_hash,
          json_extract(payload,'$.query'),json_extract(payload,'$.country'),
          json_extract(payload,'$.advertiser'),json_extract(payload,'$.url')
          FROM observations ORDER BY rowid"""):
            rawq,rawc=q,c
            a=assigned.get((source,ident))
            if a and scopes.compatible(q,c,a[0],a[1]):q,c=a[0],a[1]
            key=scopes.scope(q,c)
            if not key:
                k=(source,ident);old=missing.get(k)
                if old is None or stamp>old['captured_at']:
                    missing[k]={'source':source,'id':ident,'advertiser':advertiser,'url':url,'captured_at':stamp,'observed_query':rawq,'observed_country':rawc}
                continue
            wid=hashlib.sha256((key[0]+'\0'+key[1]).encode()).hexdigest()[:32]
            g=groups.setdefault(wid,{'key':wid,'query':q,'country':key[1],'latest_capture':stamp,'hash':hashlib.sha256(),'ads':set(),'observations':0,'sources':set()})
            g['hash'].update((source+'\0'+ident+'\0'+digest+'\0'+stamp+'\n').encode())
            g['ads'].add((source,ident));g['sources'].add(source);g['observations']+=1
            if stamp>g['latest_capture']:g['latest_capture']=stamp;g['query']=q
        for g in groups.values():
            g['revision']=g.pop('hash').hexdigest();g['ad_count']=len(g.pop('ads'));g['sources']=sorted(g['sources'])
        with self.lock:
            for k,g in groups.items():
                if self.cached.get(k,{}).get('revision')!=g['revision']:self.changed[k]=time.monotonic()
            self.cached=groups
            self.unassigned=sorted(missing.values(),key=lambda x:x['captured_at'],reverse=True)
            self.error=None
    @staticmethod
    def job_key(req):
        key=scopes.scope(req.get('query'),req.get('country'))
        return hashlib.sha256((key[0]+'\0'+key[1]).encode()).hexdigest()[:32] if key else None
    def _rows(self,c):
        groups={}
        for r in c.execute('SELECT id,status,created_at,finished_at,request_json,cancel_requested FROM jobs ORDER BY created_at DESC'):
            d=dict(r)
            try:req=json.loads(d.pop('request_json'));k=self.job_key(req)
            except (ValueError,TypeError):continue
            if k:
                d['req']=req;groups.setdefault(k,[]).append(d)
        return groups
    def queue(self,g,explicit=False):
        """Atomically link an automatic job to its exact capture revision."""
        with self.store.conn() as c:
            c.execute('BEGIN IMMEDIATE')
            if not explicit and c.execute("SELECT 1 FROM jobs WHERE status IN ('queued','running') LIMIT 1").fetchone():return None
            if c.execute("SELECT count(*) FROM jobs WHERE status='queued'").fetchone()[0]>=8:return None
            old=c.execute('SELECT revision,job_id FROM studio_auto_jobs WHERE workspace_key=?',(g['key'],)).fetchone()
            if old and old['revision']==g['revision'] and not explicit:
                prior=c.execute('SELECT status FROM jobs WHERE id=?',(old['job_id'],)).fetchone()
                if prior and prior['status']!='interrupted':return None
            jobs=self._rows(c);latest=jobs.get(g['key'],[])
            if any(x['status'] in ('queued','running') for x in latest):return None
            # Reuse confirmed facts and chosen synonyms; never repeat optional imports/live calls/model requests.
            previous=latest[0]['req'] if latest else {}
            req={'query':g['query'],'country':g['country'],'period':'User-selected timeframe','seconds':0,'live':False,'ai':False,
                 'brand':previous.get('brand',''),'feature':previous.get('feature','') if previous.get('verified') else '',
                 'offer':previous.get('offer','') if previous.get('verified') else '', 'verified':bool(previous.get('verified')),
                 'synonyms':previous.get('synonyms','')}
            jid=uuid.uuid4().hex;stamp=now()
            c.execute('INSERT INTO jobs(id,status,created_at,request_json,message) VALUES(?,?,?,?,?)',(jid,'queued',stamp,json.dumps(req,ensure_ascii=False),'Automatic product research queued from saved captures.'))
            c.execute('INSERT OR REPLACE INTO studio_auto_jobs VALUES (?,?,?,?)',(g['key'],g['revision'],jid,stamp))
        self.store.signal.set();return jid
    def refresh(self,wid):
        with self.lock:g=self.cached.get(wid)
        if not g:raise ValueError('No captured ads for this workspace.')
        return self.queue(g,explicit=True)
    def loop(self):
        conn=None;version=None
        try:
            while not self.stop_event.is_set():
                try:
                    if conn is None:conn=sqlite3.connect(self.db.as_uri()+'?mode=ro',uri=True,timeout=10)
                    current=conn.execute('PRAGMA data_version').fetchone()[0]
                    if version!=current:
                        self.scan(conn);version=current
                    with self.lock:groups=list(self.cached.values());changed=dict(self.changed)
                    for g in sorted(groups,key=lambda x:x['latest_capture'],reverse=True):
                        if time.monotonic()-changed.get(g['key'],0)>=self.debounce:
                            if self.queue(g):break
                except Exception as e:
                    with self.lock:self.error=type(e).__name__+': '+str(e)[:200]
                    if conn:conn.close();conn=None;version=None
                self.wake_event.wait(self.poll);self.wake_event.clear()
        finally:
            if conn:conn.close()
    def snapshot(self):
        with self.lock:cached={k:dict(v) for k,v in self.cached.items()};unassigned=len(self.unassigned);err=self.error
        with self.store.conn() as c:
            jobs=self._rows(c);auto={x['workspace_key']:dict(x) for x in c.execute('SELECT * FROM studio_auto_jobs')}
        for k,rows in jobs.items():
            if k not in cached:
                req=rows[0]['req'];cached[k]={'key':k,'query':req['query'],'country':req['country'],'ad_count':0,'observations':0,'sources':[],'latest_capture':None,'revision':None}
        out=[]
        for k,g in cached.items():
            rows=jobs.get(k,[]);current=rows[0] if rows else None;ready=next((x for x in rows if x['status'] in ('completed','completed_with_warnings') and self.store.artifact_root(x['id'])),None)
            a=auto.get(k);auto_job=next((x for x in rows if a and x['id']==a['job_id']),None)
            pending=next((x for x in rows if x['status'] in ('queued','running')),None)
            if pending:state=pending['status']
            elif g.get('revision') and (not a or a['revision']!=g['revision'] or (auto_job and auto_job['status']=='interrupted')):state='waiting'
            elif auto_job and auto_job['status'] in ('failed','cancelled'):state=auto_job['status']
            elif ready:state='ready'
            elif current:state=current['status']
            else:state='waiting'
            out.append({**g,'status':state,'report_id':ready['id'] if ready else None,'active_job_id':pending['id'] if pending else None,
                        'latest_job_id':current['id'] if current else None,'reports':sum(1 for x in rows if x['status'] in ('completed','completed_with_warnings')),
                        'latest_job_status':current['status'] if current else None})
        return {'items':sorted(out,key=lambda x:x.get('latest_capture') or '',reverse=True),'unassigned_count':unassigned,'automatic_research':True,'watcher_error':err}
    def missing(self,limit=100,offset=0):
        with self.lock:return {'total':len(self.unassigned),'items':self.unassigned[offset:offset+limit]}
    def assign(self,query,country,ads):
        count=scopes.assign(self.db,query,country,[(x['source'],x['id']) for x in ads]);self.wake();return count
