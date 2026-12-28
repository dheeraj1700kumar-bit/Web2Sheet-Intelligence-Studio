import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
import engine, winning_ads, creative_engine
import decision_engine as d
from ai_gateway import Gateway,ProviderError
from test_workflow import row,Q

class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.db=self.root/'research.sqlite'
        self.samples=[row(str(123456+i),text=f'Pet hair remover. Watch how to use it. {x}.') for i,x in enumerate(['Soft fabric','Special offer','Home comfort','Fast delivery','Tired of fur','Reusable brush','Clean sofa'])]
        engine.ingest(self.db,self.samples+[row('987654',country='US')])
        self.p=self.snapshot()
    def tearDown(self):self.tmp.cleanup()
    def snapshot(self):
        rows=winning_ads.load_snapshot(self.db)
        ads,_=winning_ads.select_latest(rows,Q,'IN')
        return d.packet(Q,'IN',creative_engine.analyze(rows,Q,'IN'),{},ads,[])
    def gw(self,transport,**cfg):
        return Gateway(self.root/'gateway',{'openrouter_key':'mock_key','public_text':True,**cfg},transport)
    def response(self,model):
        return {'model':model,'usage':{'cost':0},'answers':{'priority':{'type':'choice','choice':self.p['actions'][0]['id'],'confidence':.7,'probabilities':{self.p['actions'][0]['id']:.7,'collect_ads':.3}}}}
    def test_scoped_stable_and_changed(self):
        self.assertEqual(self.p['stats']['saved_ads'],7)
        self.assertTrue(self.p['eligible_for_ai'],self.p)
        self.assertNotIn('987654',json.dumps(self.p['sources']))
        duplicate=copy.deepcopy(self.samples[0]);duplicate['Captured at']='2026-12-26T00:00:00Z'
        engine.ingest(self.db,[duplicate])
        self.assertEqual(self.p['fingerprint'],self.snapshot()['fingerprint'])
        engine.ingest(self.db,[row('111111',text='Pet hair remover. Watch how to use it on chairs.')])
        updated=self.snapshot()
        self.assertEqual(updated['stats']['saved_ads'],8)
        self.assertNotEqual(self.p['fingerprint'],updated['fingerprint'])
    def test_consent_cost_and_cache(self):
        tr=Mock(side_effect=lambda endpoint,payload,key,timeout:self.response(payload['model']))
        g=self.gw(tr)
        self.assertEqual(d.evaluate(self.p,False,g)['verdict']['status'],'local_only')
        tr.assert_not_called()
        self.assertEqual(d.evaluate(self.p,True,self.gw(tr,public_text=False))['verdict']['status'],'local_only')
        tr.assert_not_called()
        result=d.evaluate(self.p,True,g)
        self.assertEqual(result['verdict']['status'],'ai_reviewed')
        endpoint,body,key,timeout=tr.call_args.args
        self.assertEqual(endpoint,'openrouter_decisions')
        self.assertEqual(body['model'],d.MODELS[0])
        self.assertTrue(all(x==0 for x in body['provider']['max_price'].values()))
        self.assertFalse(body['provider']['allow_fallbacks'])
        sent=json.dumps(body)
        for private in ('Pet hair remover','Example','123456','facebook.com','Watch how to use','mock_key'):self.assertNotIn(private,sent)
        self.assertTrue(d.evaluate(self.p,True,g)['verdict']['cached'])
        self.assertTrue(d.view(self.p,g)['verdict']['cached'])
        self.assertEqual(tr.call_count,1)
    def test_explicit_free_fallback(self):
        tr=Mock(side_effect=[ProviderError(404,'Unavailable'),self.response(d.MODELS[1])])
        result=d.evaluate(self.p,True,self.gw(tr))
        self.assertEqual(result['verdict']['model'],d.MODELS[1])
        self.assertEqual(tr.call_count,2)
    def test_nonzero_or_wrong_model_rejected(self):
        invalid=self.response(d.MODELS[0]);invalid['usage']['cost']=0.01
        wrong=self.response('paid-model')
        tr=Mock(side_effect=[invalid,wrong])
        self.assertEqual(d.evaluate(self.p,True,self.gw(tr))['verdict']['status'],'local_only')
        self.assertEqual(tr.call_count,2)
    def test_rate_limit_no_repeat(self):
        tr=Mock(side_effect=ProviderError(429,'Quota'))
        g=self.gw(tr);self.assertEqual(d.evaluate(self.p,True,g)['verdict']['status'],'local_only')
        self.assertEqual(d.evaluate(self.p,True,g)['verdict']['status'],'local_only')
        self.assertEqual(tr.call_count,1)
    def test_no_samples_no_cloud(self):
        p=d.packet(Q,'IN',{}, {}, [], [])
        tr=Mock()
        self.assertEqual(d.evaluate(p,True,self.gw(tr))['verdict']['choice'],'collect_ads')
        tr.assert_not_called()
    def test_invalid_answer(self):
        r=self.response(d.MODELS[0]);r['answers']['priority']['choice']='spend_money'
        self.assertIsNone(d.decode(self.p,d.MODELS[0],r))
        r=self.response(d.MODELS[0]);r['answers']['priority']['confidence']=float('nan')
        self.assertIsNone(d.decode(self.p,d.MODELS[0],r))
if __name__=='__main__':unittest.main()
