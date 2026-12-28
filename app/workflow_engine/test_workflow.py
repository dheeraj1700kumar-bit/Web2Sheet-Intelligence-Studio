import base64
import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

import engine
import workflow
import integrated_strategy
import visual_analysis

Q='pet hair remover'
PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a9i8AAAAASUVORK5CYII=')

def row(id,query=Q,country='IN',status='active',text='Pet hair remover. See how to use it.'):
    return {'Source':'Meta Ad Library','Library ID':id,'Ad URL':f'https://www.facebook.com/ads/library/?id={id}',
      'Source URL':f'https://www.facebook.com/ads/library/?country={country}&q={query.replace(" ","%20")}',
      'Captured at':'2026-12-25T00:00:00Z','Status':status,'Status observed at':'2026-12-25T00:00:00Z',
      'Start date (as displayed)':'2026-06-01','Advertiser':'Example <script>','Ad text':text,
      'Ad spend (as displayed)':'N/A (displayed)','Image URLs':'https://example.invalid/creative.png'}

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        obj=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        assert obj['model']=='gemma3:4b'
        vision=bool(obj['messages'][-1].get('images'))
        answer='A dark background <script>.' if vision else 'Hook: Take a closer look.\nVisual concept: Original tabletop shot.\nTest hypothesis: Compare hooks.\nVerify: Product facts.'
        body=json.dumps({'message':{'content':answer},'done_reason':'stop'}).encode()
        self.send_response(200);self.end_headers();self.wfile.write(body)

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.db=self.root/'research.sqlite'
        engine.ingest(self.db,[row('123456'),row('234567',status='inactive'),row('345678',country='US'),row('456789',query='another item')])
    def tearDown(self):self.tmp.cleanup()
    def run_demo(self,**kwargs):
        return workflow.run(self.db,Q,'IN',progress=lambda _:None,**kwargs)
    def read(self,p,name):return json.loads((p/name).read_text(encoding='utf-8'))
    def test_base_integration_and_scope(self):
        f=self.run_demo()
        s=self.read(f,'workflow_summary.json');p=self.read(f,'strategy.json')
        self.assertEqual(s['unique_ads'],2);self.assertEqual(p['copy_groups'],1)
        self.assertEqual(len(p['concepts']),5);self.assertFalse(s['ai_available'])
        raw=self.read(f,'ads.json')
        self.assertEqual({a['id'] for a in raw},{'123456','234567'})
        self.assertEqual(engine.summary(self.db)['unique_ads'],4)
        page=(f/'index.html').read_text()
        self.assertNotIn('Example <script>',page);self.assertIn('Example &lt;script&gt;',page)
        self.assertIn('N/A (displayed)',page)
        self.assertTrue((f/'market/market_report.html').is_file())
        f2=self.run_demo();self.assertNotEqual(f,f2)
    def test_market_import_and_chart(self):
        f=self.root/'research.json';f.write_text(json.dumps({'query':Q,'region':'IN','records':[
            {'source':'competitor','url':'https://example.invalid/product','title':'Example','brand':'Example','summary':'Synthetic fixture catalogue','retrieved_at':'2026-12-25'},
            {'source':'reddit','url':'https://www.reddit.com/r/example/comments/abcdef/','title':'Example','summary':'Synthetic fixture discussion of easy to use and cleaning','retrieved_at':'2026-12-25'}]}))
        c=self.root/'trend.csv';c.write_text('Week,pet hair remover: (India)\n2026-11-01,25\n2026-11-08,50\n')
        result=self.run_demo(research_json=f,trends_csv=c,period='Synthetic fixture only')
        plan=self.read(result,'strategy.json')
        self.assertEqual(plan['market']['competitor_pages'],1);self.assertEqual(plan['market']['customer_discussion_count'],1)
        self.assertEqual(plan['market']['trends_exports'],1);self.assertTrue(plan['audience_hypotheses'])
        self.assertIn('Google Trends relative interest', (result/'market/market_report.html').read_text())
    def test_visual_and_ai_real_local_http_mock(self):
        img=self.root/'fixture.png';img.write_bytes(PNG)
        srv=HTTPServer(('127.0.0.1',0),Handler);t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        endpoint=f'http://127.0.0.1:{srv.server_port}/api/chat'
        actual_ai=integrated_strategy.gemma_draft
        try:
            with patch('visual_analysis.analyse',side_effect=lambda data:real_vision(data,endpoint)) as vis, patch('integrated_strategy.gemma_draft',side_effect=lambda q,r,c,p:actual_ai(q,r,c,p,endpoint)):
                f=self.run_demo(media_file=img,ad_id='123456',ai=True)
                p=self.read(f,'strategy.json')
                self.assertEqual(len(p['visual_reviews']),1);self.assertEqual(p['visual_reviews'][0]['id'],'123456')
                self.assertTrue(p['visual_test_candidates']);self.assertTrue(p['ai_draft']['evidence_input']['visual_review_candidates'])
                self.assertIn('Hook:',p['ai_draft']['text'])
                f2=self.run_demo(media_file=img,ad_id='123456')
                self.assertEqual(vis.call_count,1)
                self.assertTrue(any('cached' in x['detail'] for x in self.read(f2,'workflow_summary.json')['stages']))
                other=workflow.run(self.db,Q,'US',progress=lambda _:None)
                self.assertEqual(len(self.read(other,'strategy.json')['visual_reviews']),0)
        finally:srv.shutdown();srv.server_close();t.join()
    def test_cloud_strategy_uses_saved_scope_and_keeps_source_links_local(self):
        import ai_gateway
        calls=[]
        def transport(provider,payload,key,timeout):
            calls.append((provider,payload))
            answer='Original concept and test plan: '+('Use the supplied record labels and validate product facts independently. '*3)
            return {'choices':[{'finish_reason':'stop','message':{'content':answer}}]}
        gateway=ai_gateway.Gateway(self.root/'gateway',{'openrouter_key':'fake','public_text':True},transport)
        with patch('ai_gateway.Gateway',return_value=gateway):
            f=self.run_demo(ai=True,cloud_text_ok=True)
            plan=self.read(f,'strategy.json')
            self.assertTrue(plan['ai_draft'])
            self.assertEqual(plan['ai_draft']['provider'],'openrouter')
            self.assertEqual(len(plan['ai_draft']['evidence_input']['ads']),1)
            self.assertEqual(plan['ai_draft']['local_source_map'][0]['library_id'],'123456')
            self.assertNotIn('facebook.com',json.dumps(calls[0][1]))
            self.assertNotIn('345678',json.dumps(calls[0][1]))
            f=self.run_demo(ai=True,cloud_text_ok=True)
            self.assertTrue(self.read(f,'strategy.json')['ai_draft']['cached'])
            self.assertEqual(len(calls),1)
    def test_cloud_vision_binds_result_and_model(self):
        from PIL import Image
        import ai_gateway
        img=self.root/'fixture-cloud.png';Image.new('RGB',(40,40),'blue').save(img)
        calls=[]
        def transport(provider,payload,key,timeout):
            calls.append((provider,payload))
            return {'status':'completed','steps':[{'type':'model_output','content':[{'type':'text','text':'Synthetic blue picture. Test an original product close-up.'}]}]}
        cfg={'google_key':'fake','google_unbilled':True,'public_media':True}
        gateway=ai_gateway.Gateway(self.root/'gateway',cfg,transport)
        with patch('ai_gateway.settings',return_value={**ai_gateway.defaults(),**cfg}),patch('ai_gateway.Gateway',return_value=gateway):
            f=self.run_demo(media_file=img,ad_id='123456',cloud_media_ok=True)
            reviews=self.read(f,'strategy.json')['visual_reviews']
            self.assertEqual(len(reviews),1)
            self.assertEqual(reviews[0]['model'],ai_gateway.MODELS['flash'][1])
            self.assertEqual(calls[0][0],'google')
            self.assertEqual(calls[0][1]['input'][1]['mime_type'],'image/jpeg')
            self.run_demo(media_file=img,ad_id='123456',cloud_media_ok=True)
            self.assertEqual(len(calls),1)
    def test_model_error_preserves_reports(self):
        with patch('integrated_strategy.gemma_draft',side_effect=RuntimeError('Test unavailable')):
            f=self.run_demo(ai=True)
        self.assertTrue((f/'index.html').is_file())
        self.assertEqual(len(self.read(f,'strategy.json')['concepts']),5)
        self.assertTrue(any(x['status']=='Failed' for x in self.read(f,'workflow_summary.json')['stages']))
    def test_no_ads_no_invented_evidence(self):
        f=workflow.run(self.db,'unknown product','IN',progress=lambda _:None)
        self.assertEqual(self.read(f,'workflow_summary.json')['unique_ads'],0)
        self.assertEqual(self.read(f,'strategy.json')['copy_groups'],0)
    def test_visual_rejects_other_scope(self):
        img=self.root/'fixture.png';img.write_bytes(PNG)
        with patch('visual_analysis.analyse') as fake:
            f=self.run_demo(media_file=img,ad_id='345678')
            fake.assert_not_called()
        self.assertTrue(any(x['stage']=='Visual analysis result' and x['status']=='Failed' for x in self.read(f,'workflow_summary.json')['stages']))
    def test_import_wrong_scope_is_not_relabelled(self):
        file=self.root/'bad.json';file.write_text(json.dumps({'query':'another product','region':'IN','records':[]}))
        f=self.run_demo(research_json=file)
        self.assertTrue(any(x['stage']=='Web/competitor research import' and x['status']=='Failed' for x in self.read(f,'workflow_summary.json')['stages']))
    def test_explicit_export_import_idempotent(self):
        f=self.root/'export.json';f.write_text(json.dumps([row('567890')]))
        x=self.run_demo(ad_export=f);self.assertEqual(self.read(x,'workflow_summary.json')['unique_ads'],3)
        y=self.run_demo(ad_export=f);self.assertEqual(self.read(y,'workflow_summary.json')['unique_ads'],3)
        self.assertEqual(engine.summary(self.db)['observations'],5)

real_vision=visual_analysis.analyse
if __name__=='__main__':unittest.main(verbosity=2)
