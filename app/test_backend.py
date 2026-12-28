"""Integration tests for authentication, queue, real workflow subprocesses, and evidence endpoints."""
import base64
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from api import create_app
from jobs import Store
sys.path.insert(0,str(Path(__file__).resolve().parent/'workflow_engine'))
import engine

ROOT=Path(__file__).resolve().parent
KEY='local_test_key_for_backend_integration'
HEAD={'X-API-Key':KEY}
TERM={'completed','completed_with_warnings','failed','cancelled','interrupted'}
def fixture(ident,query='pet hair remover',region='IN'):
    return {'Source':'Meta Ad Library','Library ID':str(ident),
      'Ad URL':f'https://www.facebook.com/ads/library/?id={ident}',
      'Source URL':f'https://www.facebook.com/ads/library/?country={region}&q={query.replace(" ","%20")}',
      'Captured at':'2026-12-25T00:00:00Z','Status':'active','Status observed at':'2026-12-25T00:00:00Z',
      'Start date (as displayed)':'2026-05-01','Advertiser':'Fixture brand',
      'Ad text':'Pet hair remover. Watch how to use it. <script>',
      'Ad spend (as displayed)':'N/A (displayed)',
      'Transparency by location':'Not disclosed in captured evidence'}

class BackendTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.db=self.root/'research.sqlite';self.state=self.root/'backend'
        engine.ingest(self.db,[fixture(123456),fixture(234567),fixture(345678,region='US'),fixture(456789,query='other product')])
        self._client=create_app(self.db,self.state,api_key=KEY)
        self.client=TestClient(self._client,base_url='http://127.0.0.1:8787')
        self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None);self.temp.cleanup()
    def submit(self,**args):
        data={'query':'pet hair remover','country':'IN'}|args
        r=self.client.post('/research',headers=HEAD,json=data)
        self.assertEqual(r.status_code,202,r.text)
        return r.json()['job_id']
    def status(self,jid):
        return self.client.get('/status/'+jid,headers=HEAD).json()
    def wait(self,jid,timeout=25):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            s=self.status(jid)
            if s['status'] in TERM:return s
            time.sleep(.12)
        self.fail('Job timeout: '+str(self.status(jid)))
    def get(self,url):
        r=self.client.get(url,headers=HEAD);self.assertEqual(r.status_code,200,r.text);return r.json()
    def upload(self,kind,name,body):
        r=self.client.post('/uploads/'+kind,headers=HEAD|{'X-Filename':name},content=body)
        self.assertEqual(r.status_code,201,r.text);return r.json()['id']
    def test_agent_local_and_feedback(self):
        jid=self.submit(agent=True)
        state=self.wait(jid)
        self.assertIn(state['status'],('completed','completed_with_warnings'),state)
        a=self.get('/agent/'+jid)
        self.assertTrue(a['available'])
        self.assertEqual(a['report']['status'],'local_only')
        self.assertEqual(a['report']['stats']['saved_ads'],2)
        r=self.client.post('/agent/'+jid+'/feedback?rating=needs_revision&focus=evidence',headers=HEAD)
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['memory']['focus_preferences'],{'evidence':1})
        self.assertEqual(self.get('/agent/'+jid)['feedback']['rating'],'needs_revision')
        self.assertEqual(self.client.post('/agent/'+jid+'/feedback?rating=bad&focus=evidence',headers=HEAD).status_code,422)
    def test_health_auth_and_host(self):
        self.assertTrue(self.client.get('/health').json()['database_ready'])
        self.assertEqual(self.client.get('/reports').status_code,401)
        self.assertEqual(self.client.get('/reports',headers={'X-API-Key':'wrong'}).status_code,401)
        self.assertEqual(self.client.get('/health',headers={'Host':'evil.example'}).status_code,400)
        self.assertEqual(self.client.get('/').status_code,200)
        self.assertEqual(self.client.get('/console.js').status_code,200)
        self.assertEqual(len(self.get('/skills')['capabilities']),6)
        self.assertFalse(self.get('/skills')['packaged_plugin'])
    def test_decision_endpoint_and_old_report(self):
        j=self.submit();state=self.wait(j)
        self.assertEqual(state['status'],'completed')
        uri='/decisions/'+j
        self.assertEqual(self.client.get(uri).status_code,401)
        p=self.get(uri)
        self.assertEqual(p['stats']['saved_ads'],2)
        self.assertEqual(p['verdict']['status'],'local_only')
        self.assertEqual(self.client.post(uri+'/evaluate',headers=HEAD,json={'confirm_public':False}).status_code,400)
        r=self.client.post(uri+'/evaluate',headers=HEAD,json={'confirm_public':True})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['verdict']['choice'],'collect_ads')
        (self._client.state.store.artifact_root(j)/'decisions.json').unlink()
        self.assertEqual(self.get(uri)['fingerprint'],p['fingerprint'])

    def test_validation_and_missing_jobs(self):
        for body in [{'query':' '},{'query':'x','country':'1X'},{'query':'x','db':'C:/secret'},
                     {'query':'x','feature':'false proof'},{'query':'x','media_upload':'1'*32}]:
            self.assertEqual(self.client.post('/research',headers=HEAD,json=body).status_code,422,body)
        self.assertEqual(self.client.get('/reports/'+'f'*32,headers=HEAD).status_code,404)
        self.assertEqual(self.client.get('/ads/../../etc/passwd',headers=HEAD).status_code,404)
        self.assertEqual(self.client.post('/uploads/research',headers=HEAD|{'X-Filename':'data.exe'},content=b'{}').status_code,400)
        self.assertEqual(self.client.post('/uploads/research',headers=HEAD|{'X-Filename':'data.json'},content=b'not json').status_code,400)
    def test_actual_workflow_subprocess(self):
        j=self.submit(country='in',synonyms='lint roller');s=self.wait(j)
        self.assertEqual(s['status'],'completed',s)
        report=self.get('/reports/'+j)
        self.assertEqual(report['summary']['unique_ads'],2)
        self.assertTrue(Path(report['local_html_report']).is_file())
        a=self.get('/ads/'+j+'?limit=1&offset=1');self.assertEqual(a['total'],2);self.assertEqual(len(a['items']),1)
        self.assertEqual(a['items'][0]['record']['country'],'IN')
        self.assertEqual(self.get('/creative-analysis/'+j)['eligible_ads'],2)
        self.assertEqual(len(self.get('/strategy/'+j)['concepts']),5)
        self.assertEqual(self.get('/trends/'+j)['export_count'],0)
        self.assertEqual(self.get('/product/'+j)['provided_synonyms'],['lint roller'])
        self.assertEqual(len(self.get('/visuals/'+j)['reviews']),0)
        self.assertEqual(engine.summary(self.db)['unique_ads'],4)
        self.assertEqual(self.get('/reports')['total'],1)
    def test_research_csv_upload_and_data_sections(self):
        evidence={'query':'pet hair remover','region':'IN','records':[
           {'source':'competitor','url':'https://example.invalid/product','title':'Fixture competitor','brand':'Fixture','summary':'Synthetic test product page','retrieved_at':'2026-12-25'},
           {'source':'reddit','url':'https://www.reddit.com/r/fixture/comments/abcdef/','title':'Fixture topic','summary':'Synthetic discussion: cleaning is difficult','retrieved_at':'2026-12-25'}]}
        r=self.upload('research','../research.json',json.dumps(evidence).encode())
        t=self.upload('trends','trend.csv',b'Week,pet hair remover: (India)\n2026-10-01,10\n2026-10-08,40\n')
        j=self.submit(research_upload=r,trends_upload=t,period='Test fixture only')
        s=self.wait(j);self.assertEqual(s['status'],'completed',s)
        self.assertEqual(self.get('/competitors/'+j)['competitor_pages'],1)
        self.assertEqual(self.get('/market/'+j)['customer_discussion_count'],1)
        trends=self.get('/trends/'+j);self.assertEqual(trends['export_count'],1)
        self.assertEqual(trends['statistics'][0]['latest_index'],40)
        for uid in [r,t]:
            self.assertEqual(self.client.delete('/uploads/'+uid,headers=HEAD).status_code,200)
        self.assertEqual(self.get('/trends/'+j)['export_count'],1)
    def test_failed_optional_import_retains_report(self):
        r=self.upload('research','mismatch.json',b'{"query":"another","region":"IN","records":[]}')
        j=self.submit(research_upload=r);s=self.wait(j)
        self.assertEqual(s['status'],'completed_with_warnings',s)
        self.assertTrue(s['report_ready']);self.assertEqual(len(self.get('/strategy/'+j)['concepts']),5)
    def test_empty_scope_and_bad_upload_type(self):
        j=self.submit(query='not in database');s=self.wait(j)
        self.assertEqual(s['status'],'completed');self.assertEqual(self.get('/ads/'+j)['total'],0)
        t=self.upload('trends','trend.csv',b'Week,Product\n2026-01-01,1\n')
        self.assertEqual(self.client.post('/research',headers=HEAD,json={'query':'x','research_upload':t}).status_code,409)
    def test_ad_export_dedupe(self):
        uid=self.upload('ads','ads.json',json.dumps([fixture(567890)]).encode())
        j=self.submit(ad_upload=uid);self.assertTrue(self.wait(j)['report_ready'])
        j=self.submit(ad_upload=uid);self.assertTrue(self.wait(j)['report_ready'])
        self.assertEqual(engine.summary(self.db)['unique_ads'],5)
        self.assertEqual(self.get('/ads/'+j)['total'],3)
    def test_cors_local_only(self):
        for origin,want in [('http://localhost:5173',True),('https://evil.example',False)]:
            r=self.client.options('/research',headers={'Origin':origin,'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'x-api-key,content-type'})
            self.assertEqual(r.headers.get('access-control-allow-origin')==origin,want)

class QueueTests(unittest.TestCase):
    def test_serial_cancel_and_restart(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);db=root/'research.sqlite';engine.ingest(db,[fixture(123456)])
            runner=root/'slow.py';runner.write_text("import time\nprint('Slow test worker running',flush=True)\ntime.sleep(60)\n")
            state=root/'test_state'
            req={'query':'pet hair remover','country':'IN'}
            with TestClient(create_app(db,state,api_key=KEY,runner=runner),base_url='http://127.0.0.1') as c:
                first=c.post('/research',headers=HEAD,json=req).json()['job_id']
                second=c.post('/research',headers=HEAD,json=req).json()['job_id']
                deadline=time.monotonic()+8
                while time.monotonic()<deadline:
                    if c.get('/status/'+first,headers=HEAD).json()['status']=='running':break
                    time.sleep(.05)
                self.assertEqual(c.get('/status/'+second,headers=HEAD).json()['status'],'queued')
                self.assertEqual(c.post('/cancel/'+second,headers=HEAD).json()['status'],'cancelled')
                c.post('/cancel/'+first,headers=HEAD)
                deadline=time.monotonic()+8
                while time.monotonic()<deadline:
                    if c.get('/status/'+first,headers=HEAD).json()['status']=='cancelled':break
                    time.sleep(.05)
                self.assertEqual(c.get('/status/'+first,headers=HEAD).json()['status'],'cancelled')
            # Completed/cancelled history persists across server restart.
            with TestClient(create_app(db,state,api_key=KEY,runner=runner),base_url='http://127.0.0.1') as c:
                self.assertEqual(c.get('/reports',headers=HEAD).json()['total'],2)
                self.assertEqual(c.get('/status/'+first,headers=HEAD).json()['status'],'cancelled')

if __name__=='__main__':unittest.main(verbosity=2)
