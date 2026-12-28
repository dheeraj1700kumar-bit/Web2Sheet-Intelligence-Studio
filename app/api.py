"""Authenticated localhost API for the Web2Sheet connected research workflow."""
import contextlib
import hmac
import json
import os
import re
import uuid
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from jobs import Store, Busy, Conflict, Missing, key_file

ROOT=Path(__file__).resolve().parent
API_VERSION='1.0.0'
KEY_HEADER=APIKeyHeader(name='X-API-Key',auto_error=False)
UPLOADS={
 'ads':({'.json'},16*1024*1024),
 'research':({'.json'},2*1024*1024),
 'trends':({'.csv'},512*1024),
 'media':({'.png','.jpg','.jpeg','.webp','.mp4','.mov','.mkv','.webm','.avi'},64*1024*1024)
}
ID_PAT=r'^[0-9a-f]{32}$'

class ResearchRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    query:str=Field(min_length=1,max_length=200)
    country:str=Field(default='IN',min_length=2,max_length=2)
    synonyms:str=Field(default='',max_length=1000)
    brand:str=Field(default='',max_length=70)
    feature:str=Field(default='',max_length=180)
    offer:str=Field(default='',max_length=120)
    verified:bool=False
    ai:bool=False
    agent:bool=False
    cloud_text_ok:bool=False
    cloud_media_ok:bool=False
    live:bool=False
    ad_upload:str|None=Field(default=None,pattern=ID_PAT)
    research_upload:str|None=Field(default=None,pattern=ID_PAT)
    trends_upload:str|None=Field(default=None,pattern=ID_PAT)
    media_upload:str|None=Field(default=None,pattern=ID_PAT)
    media_authorized:bool=False
    ad_id:str|None=Field(default=None,pattern=r'^(?:\d{5,32}|CR\d{1,40})$')
    seconds:float=Field(default=0,ge=0,le=86400,allow_inf_nan=False)
    period:str=Field(default='User-selected timeframe',max_length=120)
    @field_validator('country')
    @classmethod
    def normalize_country(cls,v):
        v=v.upper()
        if not re.fullmatch('[A-Z]{2}',v):raise ValueError('Country must be a two-letter ASCII code.')
        return v
    @field_validator('query')
    @classmethod
    def query_is_plain(cls,v):
        if any(ord(c)<32 for c in v):raise ValueError('Product name must be plain text.')
        return v
    @model_validator(mode='after')
    def validate_media(self):
        if self.cloud_text_ok and not (self.ai or self.agent):raise ValueError('Cloud text permission requires AI draft selection.')
        if self.cloud_media_ok and not self.media_upload:raise ValueError('Cloud visual permission requires a selected media upload.')
        if self.media_upload and (not self.media_authorized or not self.ad_id):
            raise ValueError('Confirm media authorization and supply the saved ad ID.')
        if not self.media_upload and self.ad_id:
            raise ValueError('ad_id requires a media upload.')
        if not self.verified and (self.feature or self.offer):
            raise ValueError('Set verified only for your own confirmed facts, or omit feature and offer.')
        return self

def safe_source_links(q,r):
    from urllib.parse import urlencode
    return {
      'meta':'https://www.facebook.com/ads/library/?'+urlencode({'active_status':'all','ad_type':'all','country':r,'q':q,'search_type':'keyword_unordered','media_type':'all'}),
      'google_ads_transparency':'https://adstransparency.google.com/',
      'google_search':'https://www.google.com/search?'+urlencode({'q':f'{q} {r} official product competitors'}),
      'reddit':'https://www.reddit.com/search/?'+urlencode({'q':q}),
      'google_trends':'https://trends.google.com/trends/explore?'+urlencode({'q':q,'geo':r,'date':'today 12-m'})
    }

def paged(values,limit,offset):
    return {'total':len(values),'limit':limit,'offset':offset,'items':values[offset:offset+limit]}

def create_app(db,state,*,api_key=None,runner=None,desktop=None):
    store=Store(state,db,runner)
    key=api_key or key_file(state)
    @contextlib.asynccontextmanager
    async def lifespan(app):
        store.start()
        try:
            if desktop:desktop.start(store)
            yield
        finally:
            if desktop:desktop.close()
            store.stop()
    app=FastAPI(title='Web2Sheet local research API',version=API_VERSION,
                description='Local MVP: saved observations, optional authorized collection, and research drafts.',
                docs_url=None,redoc_url=None,lifespan=lifespan)
    app.state.store=store
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=['127.0.0.1','localhost'])
    # Explicit local-only developer origins. No wildcard or credential cookies.
    app.add_middleware(CORSMiddleware,allow_origins=[f'http://{host}:{port}' for host in ('localhost','127.0.0.1') for port in (3000,5173)],
                       allow_methods=['GET','POST','DELETE','OPTIONS'],
                       allow_headers=['Content-Type','X-API-Key','X-Filename'],allow_credentials=False)
    @app.middleware('http')
    async def headers(request,call_next):
        resp=await call_next(request)
        resp.headers['Cache-Control']='no-store'
        resp.headers['X-Content-Type-Options']='nosniff'
        resp.headers['Referrer-Policy']='no-referrer'
        resp.headers['X-Frame-Options']='DENY'
        resp.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' blob:; media-src 'self' blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        return resp
    @app.exception_handler(Missing)
    async def missing(request,exc):return JSONResponse(status_code=404,content={'detail':str(exc)})
    @app.exception_handler(Conflict)
    async def conflict(request,exc):return JSONResponse(status_code=409,content={'detail':str(exc)})
    @app.exception_handler(Busy)
    async def busy(request,exc):return JSONResponse(status_code=429,content={'detail':str(exc)})
    def authenticate(provided:Annotated[str|None,Depends(KEY_HEADER)]=None):
        if not provided or not (hmac.compare_digest(provided.encode('utf-8'),key.encode('utf-8')) or (desktop and desktop.accepts(provided))):
            raise HTTPException(401,'Backend API key required.')
    router=APIRouter(dependencies=[Depends(authenticate)])
    def read(jid,rel):
        store.get(jid);return store.artifact(jid,rel)
    @app.get('/health')
    def health():
        return {'ok':True,'api_version':API_VERSION,'database_ready':store.ready(),
                'worker_running':bool(store.thread and store.thread.is_alive()),'desktop':bool(desktop),'creative_media':bool(desktop and desktop.media),'extension_receiver':bool(desktop and desktop.bridge_thread and desktop.bridge_thread.is_alive())}
    @app.get('/',include_in_schema=False)
    def root():return FileResponse(ROOT/'static'/'index.html',media_type='text/html')
    @app.get('/console.js',include_in_schema=False)
    def js():return FileResponse(ROOT/'static'/'console.js',media_type='application/javascript')
    @app.get('/favicon.ico',include_in_schema=False)
    def favicon():return FileResponse(ROOT/'static'/'branding'/'favicon.ico',media_type='image/x-icon')
    @app.get('/branding/{asset}',include_in_schema=False)
    def brand_asset(asset:Literal['web2sheet-logo.svg','web2sheet-icon.svg','web2sheet-icon-512.png']):
        mime='image/png' if asset.endswith('.png') else 'image/svg+xml'
        return FileResponse(ROOT/'static'/'branding'/asset,media_type=mime)
    @app.get('/console.css',include_in_schema=False)
    def css():return FileResponse(ROOT/'static'/'console.css',media_type='text/css')

    @router.get('/ai/providers')
    def ai_providers():
        from workflow_engine.ai_gateway import public_status
        return public_status()

    if desktop:
        class DesktopRedeem(BaseModel):
            ticket:str=Field(min_length=32,max_length=128)
        class AssignRow(BaseModel):
            source:Literal['meta_ad_library','google_ads_transparency']
            id:str=Field(min_length=3,max_length=50)
        class AssignReq(BaseModel):
            query:str=Field(min_length=1,max_length=200)
            country:str=Field(pattern=r'^[A-Za-z]{2}$')
            ads:list[AssignRow]=Field(min_length=1,max_length=100)
        class MediaSettings(BaseModel):
            auto_images:bool=False
            auto_visual:bool=False
            authorized:bool=False
        class MediaPermission(BaseModel):
            authorized:bool=False
            video_audio_clear:bool=False
        class MediaImport(BaseModel):
            upload_id:str=Field(pattern=ID_PAT)
            source:Literal['meta_ad_library','google_ads_transparency']
            ad_id:str=Field(min_length=3,max_length=50)
            authorized:bool=False
        class MediaBatch(BaseModel):
            limit:int=Field(default=3,ge=1,le=10)
        def media_error(exc):raise HTTPException(400,str(exc)[:250]) from exc
        class MediaVideoBatch(BaseModel):
            ids:list[str]=Field(min_length=1,max_length=30)
            authorized:bool=False
            video_audio_clear:bool=False
        @router.get('/media/settings')
        def media_settings():return desktop.media.settings()
        @router.post('/media/settings')
        def configure_media(req:MediaSettings):
            try:return desktop.media.configure(req.auto_images,req.auto_visual,req.authorized)
            except ValueError as exc:media_error(exc)
        @router.get('/media/report/{jid}')
        def media_report(jid):return desktop.media.report(read(jid,'ads.json'))
        @router.get('/media/items/{mid}/file')
        def media_file(mid):
            try:
                path,mime=desktop.media.file(mid)
                return FileResponse(path,media_type=mime)
            except ValueError as exc:raise HTTPException(404,str(exc)) from exc
        @router.post('/media/items/{mid}/collect',status_code=202)
        def collect_media(mid,req:MediaPermission):
            try:return desktop.media.request(mid,req.authorized,req.video_audio_clear)
            except ValueError as exc:media_error(exc)
        @router.post('/media/items/{mid}/analyse',status_code=202)
        def analyse_media(mid,req:MediaPermission|None=None):
            try:return desktop.media.queue_analysis(mid,bool(req and req.authorized))
            except ValueError as exc:media_error(exc)
        @router.post('/media/report/{jid}/collect-videos',status_code=202)
        def video_batch(jid,req:MediaVideoBatch):
            if not (req.authorized and req.video_audio_clear):raise HTTPException(400,'Confirm download permission and no protected music for every selected video.')
            keys={(x['source'],str(x['id'])) for x in read(jid,'ads.json')}
            try:
                rows=[desktop.media.item(mid) for mid in dict.fromkeys(req.ids)]
                if any(x['kind']!='video' or (x['source'],x['ad_id']) not in keys or x['origin']!='observed' for x in rows):raise ValueError('Choose only observed videos from this report.')
                return {'queued':[desktop.media.request(x['id'],True,True) for x in rows]}
            except ValueError as exc:media_error(exc)
        @router.post('/media/report/{jid}/analyse',status_code=202)
        def analyse_batch(jid,req:MediaBatch):
            try:return {'queued':desktop.media.batch_analysis(read(jid,'ads.json'),req.limit)}
            except ValueError as exc:media_error(exc)
        @router.post('/media/report/{jid}/import',status_code=202)
        def import_media(jid,req:MediaImport):
            rows=read(jid,'ads.json')
            matches=[x for x in rows if x['source']==req.source and str(x['id'])==req.ad_id]
            if len(matches)!=1:raise HTTPException(400,'Choose an ad in this report.')
            upload,path=store.get_upload(req.upload_id)
            if upload['kind']!='media':raise HTTPException(400,'Expected a media upload.')
            try:return desktop.media.local_import(matches[0],path,req.authorized)
            except ValueError as exc:media_error(exc)
        @router.delete('/media/items/{mid}')
        def clear_media(mid):
            try:return desktop.media.delete(mid)
            except ValueError as exc:media_error(exc)
        @router.get('/desktop/settings')
        def desk_settings():return desktop.settings()
        @router.post('/desktop/pairing-code')
        def desk_pairing():return {'pairing_code':desktop.reveal_pairing()}
        @app.post('/desktop/ticket')
        def issue_ticket(provided:Annotated[str|None,Depends(KEY_HEADER)]=None):
            if not desktop.master_allowed(provided):raise HTTPException(401,'Desktop launcher key required.')
            return {'ticket':desktop.issue()}
        @app.post('/desktop/redeem')
        def redeem(req:DesktopRedeem,request:Request):
            if request.headers.get('origin')!=f'http://127.0.0.1:{desktop.web_port}':
                raise HTTPException(403,'Open the desktop dashboard using its local shortcut.')
            return {'session_key':desktop.redeem(req.ticket)}
        @app.post('/desktop/shutdown')
        def shutdown(provided:Annotated[str|None,Depends(KEY_HEADER)]=None):
            if not desktop.master_allowed(provided):raise HTTPException(401,'Desktop launcher key required.')
            if desktop.stop_callback:desktop.stop_callback()
            return {'stopping':True}
        @router.get('/workspaces')
        def desk_workspaces():return desktop.workspaces.snapshot()
        @router.get('/workspaces/unassigned')
        def desk_unassigned(limit:Annotated[int,Query(ge=1,le=100)]=100,offset:Annotated[int,Query(ge=0)]=0):
            return desktop.workspaces.missing(limit,offset)
        @router.post('/workspaces/assign')
        def desk_assign(req:AssignReq):
            try:return {'assigned':desktop.workspaces.assign(req.query.strip(),req.country.upper(),[x.model_dump() for x in req.ads])}
            except ValueError as e:raise HTTPException(400,str(e)) from e
        @router.post('/workspaces/{wid}/refresh')
        def desk_refresh(wid:str):
            try:
                job=desktop.workspaces.refresh(wid)
                if not job:raise HTTPException(409,'A job is already running or the research queue is full.')
                return {'job_id':job}
            except ValueError as e:raise HTTPException(404,str(e)) from e

    @router.post('/uploads/{kind}',status_code=201)
    async def upload(kind:Literal['ads','research','trends','media'],request:Request,
                     filename:Annotated[str,Header(alias='X-Filename')]):
        if len(filename)>250 or '\x00' in filename:raise HTTPException(400,'Invalid filename.')
        suffix=Path(filename).suffix.lower()
        allowed,maximum=UPLOADS[kind]
        if suffix not in allowed:raise HTTPException(400,'Unsupported extension for this input.')
        if suffix in ('.png','.jpg','.jpeg','.webp'):maximum=min(maximum,12*1024*1024)
        length=request.headers.get('content-length')
        if length:
            try:n=int(length)
            except ValueError:raise HTTPException(400,'Invalid request length.')
            if not 0<n<=maximum:raise HTTPException(413,'Input exceeds the upload limit or is empty.')
        uid=uuid.uuid4().hex;path=store.upload_dir/(uid+suffix);size=0
        try:
            with path.open('xb') as out:
                async for chunk in request.stream():
                    size+=len(chunk)
                    if size>maximum:raise HTTPException(413,'Input exceeds the upload limit.')
                    out.write(chunk)
            if not size:raise HTTPException(400,'Input is empty.')
            if kind in ('ads','research'):
                try:obj=json.loads(path.read_text(encoding='utf-8-sig'))
                except (UnicodeError,json.JSONDecodeError):raise HTTPException(400,'Expected valid UTF-8 JSON.')
                if kind=='research' and not (isinstance(obj,dict) and isinstance(obj.get('records'),list)):
                    raise HTTPException(400,'Expected research JSON with query, region and records.')
                if kind=='ads' and not (isinstance(obj,list) or isinstance(obj,dict) and (isinstance(obj.get('ads'),list) or isinstance(obj.get('rows'),list))):
                    raise HTTPException(400,'Expected a Web2Sheet ads export.')
            result=store.add_upload(uid,kind,suffix,size)
        except BaseException:
            path.unlink(missing_ok=True);raise
        return result
    @router.delete('/uploads/{upload_id}')
    def delete_upload(upload_id):
        store.delete_upload(upload_id);return {'deleted':True}
    @router.post('/research',status_code=202)
    def start_research(req:ResearchRequest):
        jid=store.add(req.model_dump())
        return {'job_id':jid,'status_url':'/status/'+jid,'report_url':'/reports/'+jid}
    @router.get('/status/{job_id}')
    def status(job_id):return store.public(store.get(job_id),with_events=True)
    @router.post('/cancel/{job_id}')
    def cancel(job_id):return store.public(store.cancel(job_id),with_events=True)
    @router.get('/reports')
    def reports(limit:Annotated[int,Query(ge=1,le=100)]=20,offset:Annotated[int,Query(ge=0)]=0):
        rows,total=store.list(limit,offset)
        return {'total':total,'limit':limit,'offset':offset,'items':[store.public(x) for x in rows]}
    @router.get('/reports/{job_id}')
    def report(job_id):
        row=store.get(job_id)
        summary=store.artifact(job_id,'workflow_summary.json')
        return {'job':store.public(row),'summary':summary,'local_html_report':str(store.artifact_root(job_id)/'index.html'),
                'sections':{name:f'/{name}/{job_id}' for name in ('product','ads','competitors','market','trends','creative-analysis','visuals','strategy','agent','decisions')}}
    @router.get('/product/{job_id}')
    def product(job_id):
        req=json.loads(store.get(job_id)['request_json'])
        summary=read(job_id,'workflow_summary.json')
        query,country=req['query'],req['country']
        return {'query':query,'country':country,'provided_synonyms':[x.strip() for x in req.get('synonyms','').split(',') if x.strip()],
                'sources':safe_source_links(query,country),'captured_ads':summary.get('unique_ads',0),
                'note':'Exact user-selected search scope. No automatically verified search volumes or keyword demand.'}
    @router.get('/ads/{job_id}')
    def ads(job_id,limit:Annotated[int,Query(ge=1,le=100)]=20,offset:Annotated[int,Query(ge=0)]=0):
        raw=read(job_id,'ads.json');ranking=read(job_id,'ranking/winning_ads.json')
        lookup={(a['source'],str(a['id'])):a for a in ranking['ads']}
        values=[{'record':a,'ranking':lookup.get((a['source'],str(a['id'])))} for a in raw]
        return paged(values,limit,offset)
    @router.get('/competitors/{job_id}')
    def competitors(job_id):
        m=read(job_id,'market/market_intelligence.json')
        return {k:m[k] for k in ('query','region','competitor_pages','competitor_brand_counts','advertiser_counts')} | {
         'competitor_evidence':[x for x in m['evidence'] if x['source']=='competitor'],
         'unverified_search_candidates':[x for x in m['evidence'] if x['source']=='web_candidate'],
         'limitations':m['limitations']}
    @router.get('/market/{job_id}')
    def market(job_id):return read(job_id,'market/market_intelligence.json')
    @router.get('/trends/{job_id}')
    def trends(job_id):
        m=read(job_id,'market/market_intelligence.json')
        return {'query':m['query'],'country':m['region'],'export_count':m['trends_exports'],'statistics':m['trend_statistics'],
          'exports':[x for x in m['evidence'] if x['source']=='google_trends'],
          'note':'Relative interest from imported CSV exports only; not search volumes or sales.'}
    @router.get('/creative-analysis/{job_id}')
    def creative(job_id,limit:Annotated[int,Query(ge=1,le=100)]=20,offset:Annotated[int,Query(ge=0)]=0):
        c=read(job_id,'creative/creative_intelligence.json')
        p=read(job_id,'strategy.json')
        return {k:c[k] for k in ('unique_ads','eligible_ads','cohorts','relevance_counts','method')} | {
            'ads':paged(c['ads'],limit,offset),'visual_review_count':len(p['visual_reviews'])}
    @router.get('/visuals/{job_id}')
    def visuals(job_id):
        p=read(job_id,'strategy.json')
        return {'reviews':p['visual_reviews'],'test_candidates':p['visual_test_candidates'],
                'note':'Only submitted local images or video frames; model observations are unverified.'}
    @router.get('/strategy/{job_id}')
    def strategy(job_id):return read(job_id,'strategy.json')
    def decision_packet(job_id):
        from workflow_engine import decision_engine
        try:return read(job_id,'decisions.json')
        except Missing:
            # Rebuild only from this archived report, never mix with current DB.
            req=json.loads(store.get(job_id)['request_json'])
            return decision_engine.packet(req['query'],req['country'],read(job_id,'creative/creative_intelligence.json'),read(job_id,'market/market_intelligence.json'),read(job_id,'ads.json'),read(job_id,'strategy.json')['visual_reviews'])
    @router.get('/decisions/{job_id}')
    def decisions(job_id):
        from workflow_engine import decision_engine
        return decision_engine.view(decision_packet(job_id))
    class DecisionRequest(BaseModel):
        model_config=ConfigDict(extra='forbid',strict=True)
        confirm_public:bool=False
    @router.post('/decisions/{job_id}/evaluate')
    def evaluate_decision(job_id,req:DecisionRequest):
        from workflow_engine import decision_engine
        if not req.confirm_public:raise HTTPException(400,'Confirm authorized public aggregate evidence before cloud review.')
        if store.get(job_id)['status'] not in ('completed','completed_with_warnings'):
            raise Conflict('Wait for this research job to complete before reviewing its decisions.')
        return decision_engine.evaluate(decision_packet(job_id),approved=True)
    @router.post('/agent/test-size')
    def agent_test_size(baseline_pct:float,mde_pp:float):
        from workflow_engine.research_agent import sample_size
        try:return sample_size(baseline_pct,mde_pp)
        except ValueError as e:raise HTTPException(400,str(e))
    @router.get('/agent/{job_id}')
    def agent_report(job_id):
        from workflow_engine.research_agent import memory_summary,feedback_for
        a=read(job_id,'strategy.json').get('agent')
        if not a:return {'available':False}
        return {'available':True,'report':a,'memory':memory_summary(store.db,a['query'],a['country'],a['fingerprint']),
                'feedback':feedback_for(store.db,a['query'],a['country'],a['run_id'])}
    @router.post('/agent/{job_id}/feedback')
    def agent_feedback(job_id,rating:Literal['helpful','needs_revision'],focus:Literal['clarity','headline','visual','positioning','evidence']):
        from workflow_engine.research_agent import add_feedback
        a=read(job_id,'strategy.json').get('agent')
        if not a:raise HTTPException(404,'No agent run for this report.')
        try:return {'saved':True,'memory':add_feedback(store.db,a['query'],a['country'],a['run_id'],rating,focus)}
        except ValueError:raise HTTPException(400,'Agent feedback cannot be saved for this run.')
    @router.get('/sources')
    def sources(query:Annotated[str,Query(min_length=1,max_length=200)],country:Annotated[str,Query(pattern=r'^[A-Za-z]{2}$')]='IN'):
        return {'query':query,'country':country.upper(),'links':safe_source_links(query,country.upper()),
                'availability':{'meta':'authorized Web2Sheet capture / JSON import',
                'google_ads_transparency':'authorized capture / JSON import',
                'google_trends':'CSV import',
                'reddit_configured':bool(os.getenv('REDDIT_ACCESS_TOKEN') and os.getenv('REDDIT_USER_AGENT') and os.getenv('REDDIT_APPROVED','').lower()=='true'),
                'search_configured':bool(os.getenv('SEARXNG_URL') and os.getenv('SEARXNG_APPROVED','').lower()=='true')},
                'note':'Configured does not mean authorized or successfully tested. No new network collection happens in this endpoint.'}
    @router.get('/skills')
    def skills():
        return {'packaged_plugin':False,'capabilities':[
          {'name':'Product Intelligence','endpoint':'/product/{job_id}','status':'user query and supplied synonyms; automatic keyword discovery incomplete'},
          {'name':'Competitor Research','endpoint':'/competitors/{job_id}','status':'saved evidence and configured approved search adapter'},
          {'name':'Advertisement Discovery','endpoint':'/ads/{job_id}','status':'saved Web2Sheet observations and authorized imports'},
          {'name':'Creative Intelligence','endpoint':'/creative-analysis/{job_id}','status':'copy heuristics and optional local visual review'},
          {'name':'Market Intelligence','endpoint':'/market/{job_id}','status':'saved discussions and Trends CSV; approved live sources optional'},
          {'name':'Marketing Strategy','endpoint':'/strategy/{job_id}','status':'rule-based concepts and optional configured AI draft'}]}
    app.include_router(router)
    return app
