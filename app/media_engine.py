"""Authorized local creative library: persisted media and low-memory model queues."""
import collections,contextlib,datetime,hashlib,http.client,ipaddress,json,os,re,shutil,socket,sqlite3,ssl,subprocess,sys,tempfile,threading,time,uuid
from pathlib import Path
from urllib.parse import urlsplit
from media_tools import image_preview,video_preview,ffmpeg
from media_visual_worker import PROMPT_VERSION
LIMIT_IMAGE=12*1024*1024
LIMIT_VIDEO=64*1024*1024
QUOTA=512*1024*1024
MAX_ASSETS_PER_AD=8
MAX_AUTOMATIC_AI=3
KEY=re.compile(r'^[a-f0-9]{32}$')
CDNS={'meta_ad_library':('fbcdn.net','cdninstagram.com'), 'google_ads_transparency':('googleusercontent.com','gstatic.com','googlevideo.com')}
LIVE_FIELDS={'Image URLs':'image','Video poster URLs':'poster','Video URLs':'video'}
PROMPT_ID=PROMPT_VERSION
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def ident(*values):return hashlib.sha256('\0'.join(str(v) for v in values).encode()).hexdigest()[:32]

def allowed_url(url,source):
    try:
        p=urlsplit(url);h=(p.hostname or '').lower()
        return (p.scheme=='https' and not p.username and not p.password and p.port in (None,443)
                and not p.fragment and len(url)<=8192 and any(h==d or h.endswith('.'+d) for d in CDNS.get(source,()))
                and not any(ord(c)<33 for c in url))
    except (ValueError,TypeError):return False

def urls(value):
    if isinstance(value,list):
        for v in value:yield from urls(v)
    elif isinstance(value,str):
        # Scanner serializes URL lists with a literal " | " separator.
        for v in re.split(r'\s+\|\s+|\s*\n\s*',value):
            v=v.strip()
            if v.startswith('https://'):yield v

def references(row):
    source=row.get('source');e=row.get('original_evidence') or {};out=[];seen=set()
    # Posters first for video ads; each distinct observed ref remains independently linked.
    for field,typ,maximum in [('Video URLs','video',2),('Video poster URLs','poster',2),('Image URLs','image',4),('Embedded video links','video',1)]:
        taken=0
        for u in urls(e.get(field)):
            if u in seen or len(u)>8192 or any(ord(c)<33 for c in u):continue
            try:
                parsed=urlsplit(u)
                if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password:continue
            except ValueError:continue
            seen.add(u);out.append((typ,u));taken+=1
            if taken>=maximum:break
    # Bound cache work while retaining raw refs in the existing evidence JSON.
    return out[:MAX_ASSETS_PER_AD]

def public_fetch(url,source,kind,dest,limit):
    """Fetch only an exact publicly observed CDN file, no cookies/redirects or hidden API.
    Protect loopback service from arbitrary URLs, DNS rebinding and large payloads."""
    if not allowed_url(url,source):raise ValueError('Captured host is not an approved media CDN; open the source ad or import a permitted file.')
    p=urlsplit(url);host=p.hostname
    results=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    ips=sorted(set(x[4][0] for x in results))
    if not ips or any(not ipaddress.ip_address(ip).is_global for ip in ips):
        raise ValueError('CDN DNS did not resolve exclusively to public addresses.')
    conn=http.client.HTTPSConnection(host,443,timeout=12,context=ssl.create_default_context())
    # Pin the validated IP while retaining hostname TLS verification and SNI.
    conn._create_connection=lambda addr,timeout,source_address:socket.create_connection((ips[0],443),timeout,source_address)
    path=p.path or '/'
    if p.query:path+='?'+p.query
    accepts='video/mp4, video/webm' if kind=='video' else 'image/jpeg, image/png, image/webp, image/gif'
    try:
        conn.request('GET',path,headers={'Accept':accepts,'User-Agent':'Web2Sheet-Studio/1.1 public-creative-research','Connection':'close'})
        r=conn.getresponse()
        if r.status!=200:raise ValueError('Public CDN returned HTTP '+str(r.status)+'. Link may be expired, restricted or unavailable; rescan or use a permitted local file.')
        mime=(r.getheader('Content-Type') or '').split(';')[0].lower()
        permitted=('video/mp4','video/webm') if kind=='video' else ('image/jpeg','image/png','image/webp','image/gif')
        if mime not in permitted:raise ValueError('Direct file type is not supported. Streaming manifests and embedded players are not downloaded.')
        size=r.getheader('Content-Length')
        if size and (not size.isdigit() or not 0<int(size)<=limit):raise ValueError('Media exceeds the size limit.')
        deadline=time.monotonic()+45;length=0
        with dest.open('wb') as f:
            while True:
                if time.monotonic()>deadline:raise TimeoutError('CDN read exceeded the time budget.')
                chunk=r.read(min(65536,limit-length+1))
                if not chunk:break
                length+=len(chunk)
                if length>limit:raise ValueError('Media exceeds the size limit.')
                f.write(chunk)
        if not length:raise ValueError('Empty media response.')
    finally:conn.close()

class Media:
    def __init__(self,store,fetch=public_fetch,analysis=None,poll=2):
        self.store=store; self.db=store.db;self.root=store.root/'creative_media';self.root.mkdir(parents=True,exist_ok=True)
        self.assets=self.root/'assets';self.assets.mkdir(exist_ok=True)
        self.inbox=self.root/'inbox';self.inbox.mkdir(exist_ok=True)
        self.index=self.root/'media.sqlite';self.fetch=fetch;self.analysis=analysis
        self.poll=poll;self.stop=threading.Event();self.signal=threading.Event();self.ai_signal=threading.Event()
        self.threads=[];self.proc=None;self.proc_lock=threading.Lock();self.error=None
    @contextlib.contextmanager
    def conn(self):
        c=sqlite3.connect(self.index,timeout=20);c.row_factory=sqlite3.Row
        try:
            with c:yield c
        finally:c.close()
    def initialize(self):
        with self.conn() as c:
            c.executescript("""PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS assets(
            id TEXT PRIMARY KEY,source TEXT NOT NULL,ad_id TEXT NOT NULL,kind TEXT NOT NULL,origin TEXT NOT NULL,url TEXT,
            status TEXT NOT NULL,reason TEXT,path TEXT,digest TEXT,mime TEXT,size INTEGER,meta TEXT,created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,analysis_status TEXT NOT NULL DEFAULT 'not_requested',analysis_json TEXT,analysis_error TEXT,auto_at TEXT);
            CREATE INDEX IF NOT EXISTS asset_ad ON assets(source,ad_id);
            CREATE INDEX IF NOT EXISTS asset_tasks ON assets(status,analysis_status);
            CREATE TABLE IF NOT EXISTS analysis_cache(digest TEXT NOT NULL,kind TEXT NOT NULL,prompt TEXT NOT NULL,output TEXT NOT NULL,
            PRIMARY KEY(digest,kind,prompt));
            """)
            if 'cloud_ok' not in {r[1] for r in c.execute('PRAGMA table_info(assets)')}:
                c.execute('ALTER TABLE assets ADD COLUMN cloud_ok INTEGER NOT NULL DEFAULT 0')
            c.execute("UPDATE assets SET status='queued' WHERE status='collecting'")
            c.execute("UPDATE assets SET analysis_status='queued' WHERE analysis_status='analysing'")
    def start(self):
        self.initialize()
        self.threads=[threading.Thread(target=self.loop,name='creative-collection',daemon=True),threading.Thread(target=self.ai_loop,name='creative-vision',daemon=True)]
        for t in self.threads:t.start()
    def close(self):
        self.stop.set();self.signal.set();self.ai_signal.set()
        with self.proc_lock:
            if self.proc and self.proc.poll() is None:
                self.proc.terminate()
        for t in self.threads:t.join(timeout=3)
    def wake(self):self.signal.set()
    def settings(self):
        with self.conn() as c:
            s={x['key']:x['value']=='true' for x in c.execute('SELECT * FROM settings')}
            n=c.execute("SELECT coalesce(sum(size),0) FROM (SELECT max(size) size FROM assets WHERE status='ready' GROUP BY digest)").fetchone()[0]
        return {'auto_images':s.get('auto_images',False),'auto_visual':s.get('auto_visual',False),'storage_bytes':n,'quota_bytes':QUOTA,'image_limit':LIMIT_IMAGE,'video_limit':LIMIT_VIDEO,
                'ffmpeg_available':bool(ffmpeg()),'auto_model_budget_per_day':MAX_AUTOMATIC_AI,'worker_error':self.error}
    def configure(self,auto_images,auto_visual,authorized):
        if (auto_images or auto_visual) and not authorized:raise ValueError('Confirm permitted media collection and local AI processing.')
        with self.conn() as c:
            for k,v in [('auto_images',auto_images),('auto_visual',auto_visual)]:
                c.execute('INSERT OR REPLACE INTO settings VALUES (?,?)',(k,'true' if v else 'false'))
            if auto_images:c.execute("UPDATE assets SET status='queued',reason='automatic',updated_at=? WHERE origin='observed' AND kind IN ('image','poster') AND status='reference'",(now(),))
            else:
                # Disable pending auto downloads; explicit manual requests stay queued.
                c.execute("UPDATE assets SET status='reference',reason='Automatic collection disabled.' WHERE origin='observed' AND kind IN ('image','poster') AND status='queued' AND reason='automatic'")
            if not auto_visual:c.execute("UPDATE assets SET analysis_status='not_requested',auto_at=NULL WHERE analysis_status='queued' AND auto_at IS NOT NULL")
        self.signal.set();self.ai_signal.set();return self.settings()
    def discover(self,rows):
        settings=self.settings();count=0
        with self.conn() as c:
            for r in rows:
                source,k=r.get('source'),str(r.get('id',''))
                if source not in CDNS or not k:continue
                for kind,u in references(r):
                    mid=ident(source,k,kind,u)
                    eligible=allowed_url(u,source)
                    origin='observed' if eligible else 'link_only'
                    state='queued' if eligible and settings['auto_images'] and kind!='video' else 'reference'
                    reason='automatic' if state=='queued' else ('Only a source link is available; open original ad or attach an authorized file.' if not eligible else 'Video requires explicit download permission, or upload a local file.' if kind=='video' else 'Enable permitted auto collection or collect this creative.')
                    ts=now()
                    cur=c.execute("INSERT OR IGNORE INTO assets(id,source,ad_id,kind,origin,url,status,reason,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",(mid,source,k,kind,origin,u,state,reason,ts,ts))
                    count+=cur.rowcount
        if count:self.signal.set()
        return count
    def scan(self,dbconn):
        # Read only the latest normalized records, not hidden platform endpoints.
        data=[]
        for row in dbconn.execute('SELECT payload FROM records'):
            try:data.append(json.loads(row[0]))
            except (TypeError,ValueError):continue
        return self.discover(data)
    def item(self,mid):
        if not KEY.fullmatch(mid):raise ValueError('Invalid media identifier.')
        with self.conn() as c:row=c.execute('SELECT * FROM assets WHERE id=?',(mid,)).fetchone()
        if not row:raise ValueError('Media reference not found.')
        return dict(row)
    def file(self,mid):
        row=self.item(mid)
        if row['status']!='ready' or not row['path']:raise ValueError('Media file is not cached yet.')
        p=(self.assets/row['path']).resolve()
        if p.parent!=self.assets.resolve() or not p.is_file():raise ValueError('Local cached file is missing.')
        return p,row['mime']
    def request(self,mid,authorized,video_audio_clear=False):
        row=self.item(mid)
        if not authorized:raise ValueError('Confirm permission to save this exact creative.')
        if row['origin']!='observed':raise ValueError('Upload the authorized local file again if its processing failed.')
        if row['kind']=='video' and not video_audio_clear:raise ValueError('Save a direct video only if downloading is permitted and it contains no protected music. Otherwise open the source or upload your authorized local file.')
        with self.conn() as c:
            c.execute("UPDATE assets SET status='queued',reason='manual',updated_at=? WHERE id=? AND status IN ('reference','unavailable','failed')",(now(),mid))
        self.signal.set()
        return self.public(self.item(mid))
    def local_import(self,row,upload_path,authorized):
        if not authorized:raise ValueError('Confirm authorization to use this local file.')
        p=Path(upload_path)
        suffix=p.suffix.lower()
        kind='image' if suffix in ('.png','.jpg','.jpeg','.webp') else 'video'
        if p.stat().st_size>(LIMIT_IMAGE if kind=='image' else LIMIT_VIDEO):raise ValueError('Local media exceeds allowed size.')
        # Copy the authorized local upload, then process asynchronously; original is retained by the user.
        mid=uuid.uuid4().hex
        dest=self.inbox/(mid+suffix)
        shutil.copyfile(p,dest)
        try:
            with self.conn() as c:
                ts=now();c.execute("INSERT INTO assets(id,source,ad_id,kind,origin,status,reason,path,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",(mid,row['source'],str(row['id']),kind,'user_upload','queued','manual',dest.name,ts,ts))
        except BaseException:dest.unlink(missing_ok=True);raise
        self.signal.set();return self.public(self.item(mid))
    @staticmethod
    def public(row):
        public={k:row[k] for k in ('id','source','ad_id','kind','origin','status','reason','mime','size','created_at','updated_at','analysis_status','analysis_error')}
        public['metadata']=json.loads(row['meta']) if row.get('meta') else {}
        public['analysis']=json.loads(row['analysis_json']) if row.get('analysis_json') else None
        return public
    def report(self,rows):
        # Always discover existing report refs too, including historical scopes. No network here.
        self.discover(rows)
        lookup={(r['source'],str(r['id'])):r for r in rows}
        items=[]
        with self.conn() as c:
            for x in c.execute("SELECT * FROM assets ORDER BY created_at DESC"):
                r=dict(x);ad=lookup.get((r['source'],r['ad_id']))
                if not ad:continue
                z=self.public(r);z['advertiser']=ad.get('advertiser');z['ad_url']=ad.get('url');z['copy']=str(ad.get('text') or '')[:500];items.append(z)
        # Group by ad ID, not media variant, and avoid counting repeated model outputs per ad.
        statuses=collections.Counter(x['status'] for x in items);kinds=collections.Counter(x['kind'] for x in items)
        model_ads={};chosen=sorted(items,key=lambda x:0 if x['kind']=='video' else 1 if x['kind']=='image' else 2)
        for x in chosen:
            a=x['analysis'];key=(x['source'],x['ad_id'])
            if a and a.get('structured') and key not in model_ads:model_ads[key]=x
        styles=collections.defaultdict(list);hooks=collections.defaultdict(list);ctas=collections.defaultdict(list)
        for x in model_ads.values():
            a=x['analysis'];ref={'source':x['source'],'ad_id':x['ad_id'],'advertiser':x['advertiser'],'media_id':x['id'],'input_kind':a.get('input_kind')}
            for table,k in [(styles,'style'),(hooks,'hook'),(ctas,'cta')]:
                if a.get(k) not in ('unclear','not visible',None):table[a[k]].append(ref)
        def tab(data):return sorted([{'label':k,'ads':len(v),'evidence':v} for k,v in data.items()],key=lambda x:-x['ads'])
        # Original test suggestions, not performance rankings. Only evidence reviewed by model.
        style_suggestions={'product close-up':'Test an independently shot product close-up against a simple real-life use case.',
          'product demonstration':'Test a short, independently filmed demonstration with a clear before/use/after sequence, using only substantiated claims.',
          'lifestyle':'Test a real use context against a clean product-only composition. Keep the message consistent.',
          'testimonial-style':'Test a genuine, permissioned customer quotation against your own product demonstration. Do not invent testimonials.',
          'comparison':'Test a fair, substantiated side-by-side comparison using your own assets.',
          'text-led graphic':'Test a sparse headline-led design against your own product photo. Keep the same offer and CTA.'}
        tests=[]
        for style in tab(styles)[:4]:
            if style['label'] in style_suggestions:tests.append({'idea':style_suggestions[style['label']],'observed_style':style['label'],'evidence':style['evidence'],'status':'Original test hypothesis; not a proven winning format.'})
        return {'items':items,'ads_with_refs':len({(x['source'],x['ad_id']) for x in items}),'ads_with_files':len({(x['source'],x['ad_id']) for x in items if x['status']=='ready'}),'total_ads':len(rows),
                'status_counts':dict(statuses),'kind_counts':dict(kinds),'analysis_counts':dict(collections.Counter(x['analysis_status'] for x in items)),
                'comparison':{'reviewed_ads':len(model_ads),'styles':tab(styles),'hooks':tab(hooks),'ctas':tab(ctas),'tests':tests,
                              'note':'Distinct ads with structured model observations only. Still images/posters and sampled frames are not full-video analysis, ad results or audience data.'},'settings':self.settings()}
    def queue_analysis(self,mid,cloud_authorized=False):
        r=self.item(mid)
        if r['status']!='ready':raise ValueError('Collect or upload the creative first.')
        with self.conn() as c:
            if r['analysis_status'] not in ('queued','analysing') and (r['analysis_status']!='ready' or cloud_authorized):
                c.execute("UPDATE assets SET analysis_status='queued',analysis_error=NULL,cloud_ok=? WHERE id=?",(int(cloud_authorized),mid))
        self.ai_signal.set();return self.public(self.item(mid))
    def batch_analysis(self,rows,limit=3):
        data=self.report(rows)
        used=set();queued=[]
        for x in sorted(data['items'],key=lambda x:(0 if x['kind']=='video' else 1 if x['kind']=='image' else 2,x['created_at'])):
            key=(x['source'],x['ad_id'])
            if key in used or x['status']!='ready':continue
            used.add(key)
            if x['analysis_status'] in ('ready','queued','analysing'):continue
            self.queue_analysis(x['id']);queued.append(x['id'])
            if len(queued)>=limit:break
        return queued
    def auto_analysis(self):
        settings=self.settings()
        if not settings['auto_visual']:return
        if self.analysis is None:
            try:
                from workflow_engine.ai_gateway import settings as ai_settings
                if not ai_settings()['local_fallback']:return
            except RuntimeError:return
        today=now()[:10]
        with self.conn() as c:
            c.execute('BEGIN IMMEDIATE')
            used=c.execute("SELECT count(*) FROM assets WHERE auto_at LIKE ?",(today+'%',)).fetchone()[0]
            if used>=MAX_AUTOMATIC_AI:return
            rows=c.execute("""SELECT a.id,a.source,a.ad_id FROM assets a WHERE a.status='ready' AND a.analysis_status='not_requested'
              AND NOT EXISTS(SELECT 1 FROM assets b WHERE b.source=a.source AND b.ad_id=a.ad_id AND b.analysis_status IN ('ready','queued','analysing'))
              ORDER BY CASE a.kind WHEN 'video' THEN 0 WHEN 'image' THEN 1 ELSE 2 END,a.created_at DESC LIMIT 30""").fetchall()
            seen=set()
            for x in rows:
                key=(x['source'],x['ad_id'])
                if key in seen:continue
                seen.add(key);c.execute("UPDATE assets SET analysis_status='queued',auto_at=? WHERE id=?",(now(),x['id']));used+=1
                if used>=MAX_AUTOMATIC_AI:break
        self.ai_signal.set()
    def _claim(self,column,queued,running):
        with self.conn() as c:
            c.execute('BEGIN IMMEDIATE')
            where="status='ready' AND " if column=='analysis_status' else ''
            row=c.execute(f"SELECT * FROM assets WHERE {where}{column}=? ORDER BY created_at LIMIT 1",(queued,)).fetchone()
            if not row:return None
            c.execute(f"UPDATE assets SET {column}=?,updated_at=? WHERE id=?",(running,now(),row['id']))
        return dict(row)
    def _collect(self,row):
        mid=row['id'];kind=row['kind'];limit=LIMIT_VIDEO if kind=='video' else LIMIT_IMAGE
        try:
            with tempfile.TemporaryDirectory(dir=self.root) as tmp:
                tmp=Path(tmp);raw=tmp/'input';result=tmp/('preview.mp4' if kind=='video' else 'preview.jpg')
                if row['origin']=='user_upload':
                    raw=(self.inbox/row['path']).resolve()
                    if raw.parent!=self.inbox.resolve() or not raw.is_file():raise ValueError('Queued local upload is missing.')
                else:
                    self.fetch(row['url'],row['source'],kind,raw,limit)
                if raw.stat().st_size>limit:raise ValueError('Input exceeds the size limit.')
                meta=video_preview(raw,result) if kind=='video' else image_preview(raw,result)
                size=result.stat().st_size
                if size>LIMIT_VIDEO:raise ValueError('Processed preview is too large.')
                digest=hashlib.sha256(result.read_bytes()).hexdigest()
                dest=self.assets/(digest+result.suffix)
                if not dest.exists():
                    if self.settings()['storage_bytes']+size>QUOTA:raise ValueError('Local cache quota reached (512 MB). Remove unwanted media or use source links.')
                    os.replace(result,dest)
                with self.conn() as c:
                    c.execute("UPDATE assets SET status='ready',reason=NULL,path=?,digest=?,mime=?,size=?,meta=?,updated_at=? WHERE id=?",(dest.name,digest,meta['mime'],size,json.dumps(meta),now(),mid))
                if row['origin']=='user_upload':raw.unlink(missing_ok=True)
        except Exception as e:
            reason=str(e) if isinstance(e,(ValueError,TimeoutError)) else 'Creative unavailable or could not be decoded. Rescan or provide an authorized local file.'
            # Do not persist URL/HTTP credentials/tracebacks.
            with self.conn() as c:c.execute("UPDATE assets SET status='unavailable',reason=?,updated_at=? WHERE id=?",(reason[:250],now(),mid))
            if row['origin']=='user_upload' and row.get('path'):
                p=self.inbox/row['path']
                if p.parent==self.inbox:p.unlink(missing_ok=True)
    def _analyse(self,row):
        mid=row['id'];cache_key=(row['digest'],row['kind'],PROMPT_ID+('-cloud-v1' if row.get('cloud_ok') else ''))
        try:
            p,_=self.file(mid)
            with self.conn() as c:previous=c.execute("SELECT output FROM analysis_cache WHERE digest=? AND kind=? AND prompt=?",cache_key).fetchone()
            if previous:output=json.loads(previous['output'])
            elif self.analysis:output=self.analysis(p,row['kind'])
            else:
                with tempfile.TemporaryDirectory(dir=self.root) as tmp:
                    dest=Path(tmp)/'analysis.json'
                    cmd=[sys.executable,str(Path(__file__).resolve().parent/'media_visual_worker.py'),str(p),row['kind'],str(dest)]+(['--approved-cloud'] if row.get('cloud_ok') else [])
                    with self.proc_lock:
                        if self.stop.is_set():raise RuntimeError('Studio is stopping.')
                        self.proc=subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                        proc=self.proc
                    try:proc.wait(timeout=2700)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait();raise RuntimeError('Visual task reached its time limit. Retry later.')
                    finally:
                        with self.proc_lock:self.proc=None
                    if self.stop.is_set():raise RuntimeError('Studio is stopping.')
                    if not dest.is_file():raise RuntimeError('Vision worker did not produce a result. Check Python, FFmpeg and your configured AI provider.')
                    output=json.loads(dest.read_text(encoding='utf-8'))
                    if output.get('error'):raise RuntimeError(str(output['error']))
                    if proc.returncode:raise RuntimeError('Visual analysis failed.')
            if not isinstance(output,dict) or not output.get('visual_observation'):raise ValueError('No visual result.')
            serialized=json.dumps(output,ensure_ascii=False)
            with self.conn() as c:
                c.execute("INSERT OR REPLACE INTO analysis_cache VALUES(?,?,?,?)",(*cache_key,serialized))
                c.execute("UPDATE assets SET analysis_status='ready',analysis_json=?,analysis_error=NULL,updated_at=? WHERE id=?",(serialized,now(),mid))
        except Exception as e:
            status='queued' if self.stop.is_set() else 'failed'
            with self.conn() as c:c.execute("UPDATE assets SET analysis_status=?,analysis_error=?,updated_at=? WHERE id=?",(status,str(e)[:250],now(),mid))
    def delete(self,mid):
        self.item(mid)
        with self.conn() as c:
            c.execute('BEGIN IMMEDIATE')
            row=dict(c.execute('SELECT * FROM assets WHERE id=?',(mid,)).fetchone())
            if row['status']=='collecting' or row['analysis_status']=='analysing':raise ValueError('Wait for this active task to finish before clearing the file.')
            c.execute("UPDATE assets SET status='unavailable',reason='Cleared from local cache by you.',path=NULL,size=NULL,digest=NULL,meta=NULL,mime=NULL,analysis_status='not_requested',analysis_json=NULL,analysis_error=NULL,cloud_ok=0 WHERE id=?",(mid,))
            if row.get('digest') and not c.execute("SELECT 1 FROM assets WHERE digest=? AND status='ready'",(row['digest'],)).fetchone():
                p=self.assets/row['path']
                if p.parent==self.assets:p.unlink(missing_ok=True)
            elif row['origin']=='user_upload' and row['status']=='queued' and row.get('path'):
                p=self.inbox/row['path']
                if p.parent==self.inbox:p.unlink(missing_ok=True)
        return self.public(self.item(mid))
    def loop(self):
        conn=None;version=None;last_error=0
        try:
            while not self.stop.is_set():
                try:
                    if conn is None:conn=sqlite3.connect(self.db.as_uri()+'?mode=ro',uri=True,timeout=10)
                    current=conn.execute('PRAGMA data_version').fetchone()[0]
                    if current!=version:self.scan(conn);version=current
                    self.error=None
                    row=self._claim('status','queued','collecting')
                    if row:self._collect(row);self.auto_analysis();continue
                    self.auto_analysis()
                except Exception as e:
                    self.error='Media worker: '+type(e).__name__
                    if conn:conn.close();conn=None;version=None
                self.signal.wait(self.poll);self.signal.clear()
        finally:
            if conn:conn.close()
    def ai_loop(self):
        while not self.stop.is_set():
            try:
                # Model gate serializes optional existing text/vision workers too.
                row=self._claim('analysis_status','queued','analysing')
                if row:self._analyse(row);continue
            except Exception:self.error='Visual queue is temporarily unavailable.'
            self.ai_signal.wait(self.poll);self.ai_signal.clear()
