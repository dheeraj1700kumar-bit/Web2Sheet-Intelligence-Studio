"""Offline protocol, routing and persistence checks. No external calls or real keys."""
import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from workflow_engine.ai_gateway import Gateway, GatewayError, ProviderError, MODELS, LIMITS

PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8AAwCAO+a9i8AAAAASUVORK5CYII=')
CONF={'openrouter_key':'synthetic-or-key','google_key':'synthetic-google-key','google_unbilled':True,
      'public_text':True,'public_media':True}

def reply(p,t='A useful original test idea.'):
    if p=='openrouter':
        return {'choices':[{'finish_reason':'stop','message':{'content':t}}]}
    return {'status':'completed','steps':[{'type':'thought','content':[{'type':'text','text':'do not return thought'}]},
                              {'type':'model_output','content':[{'type':'text','text':t}]}]}

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.calls=[]
    def tearDown(self):self.tmp.cleanup()
    def transport(self,provider,payload,key,timeout):
        self.calls.append((provider,payload,key,timeout))
        self.assertLessEqual(timeout,45)
        return reply(provider)
    def g(self,cfg=None,tr=None):
        return Gateway(self.root, CONF if cfg is None else cfg,tr or self.transport)
    def complete(self,g,task='strategy',prompt='synthetic public copy',**kw):
        return g.complete(task,'synthetic system',prompt,public_approved=True,**kw)
    def test_default_disabled(self):
        with self.assertRaises(GatewayError):self.complete(self.g({}))
        self.assertEqual(self.calls,[])
    def test_permission_and_paid_override(self):
        g=self.g()
        with self.assertRaises(GatewayError):g.complete('strategy','sys','hello')
        with self.assertRaises(GatewayError):self.complete(g,override_model='gpt-paid')
        self.assertEqual(self.calls,[])
    def test_free_routing_and_cache_across_process_instances(self):
        first=self.complete(self.g())
        self.assertEqual(first.model,MODELS['glm'][1])
        self.assertEqual(self.calls[0][1]['provider']['max_price'],{'prompt':0,'completion':0,'request':0,'image':0})
        self.assertNotIn('models',self.calls[0][1])
        second=self.complete(self.g())
        self.assertTrue(second.cached)
        self.assertEqual(len(self.calls),1)
        changed=self.complete(self.g(),prompt='changed evidence')
        self.assertFalse(changed.cached)
        self.assertEqual(len(self.calls),2)
    def test_model_and_provider_fallback_429(self):
        def tr(p,b,k,t):
            self.calls.append((p,b))
            if p=='openrouter':raise ProviderError(429,'quota')
            return reply(p)
        result=self.complete(self.g(tr=tr))
        self.assertEqual(result.model,MODELS['flash'][1])
        self.assertEqual([x[0] for x in self.calls],['openrouter','google'])
        self.assertFalse(self.calls[-1][1]['store'])
        self.assertEqual(result.text,'A useful original test idea.')
        self.assertEqual(result.attempts,2)
    def test_timeout_blocks_model_not_other_models(self):
        def tr(p,b,k,t):
            self.calls.append((p,b))
            if b['model']==MODELS['helium'][1]:raise ProviderError('timeout','network or model time out')
            return reply(p)
        g=self.g(tr=tr)
        with self.assertRaises(GatewayError):self.complete(g,override_model='helium')
        with self.assertRaisesRegex(GatewayError,'not attempted.*cooldown'):
            self.complete(g,override_model='helium')
        result=self.complete(g,override_model='flash')
        self.assertEqual(result.model,MODELS['flash'][1])
        self.assertEqual(len(self.calls),2)
    def test_429_still_protects_entire_provider(self):
        def tr(p,b,k,t):
            self.calls.append((p,b))
            raise ProviderError(429,'quota')
        g=self.g(tr=tr)
        with self.assertRaises(GatewayError):self.complete(g,override_model='glm')
        with self.assertRaisesRegex(GatewayError,'not attempted.*cooldown'):
            self.complete(g,override_model='nemotron')
        self.assertEqual(len(self.calls),1)
    def test_free_router_disabled_unless_explicitly_enabled(self):
        g=self.g()
        with self.assertRaises(GatewayError):self.complete(g,override_model='free_router')
        self.assertEqual(self.calls,[])
    def test_free_router_keeps_zero_price_and_resolved_model(self):
        def tr(p,b,k,t):
            self.calls.append((p,b))
            return {**reply(p),'model':'google/gemma-4-31b-it:free'}
        cfg={**CONF,'allow_free_router':True}
        result=self.complete(self.g(cfg,tr))
        self.assertEqual(result.model,'google/gemma-4-31b-it:free')
        self.assertEqual(self.calls[0][1]['model'],'openrouter/free')
        self.assertEqual(self.calls[0][1]['provider']['max_price']['prompt'],0)
        self.assertNotIn('models',self.calls[0][1])
        self.assertTrue(self.complete(self.g(cfg,tr)).cached)
        self.assertEqual(len(self.calls),1)
    def test_free_router_rejects_missing_or_non_free_metadata(self):
        for model in ('','paid/model','other'):
            def tr(p,b,k,t):return {**reply(p),'model':model}
            with self.assertRaises(GatewayError):
                self.complete(self.g({**CONF,'allow_free_router':True},tr),override_model='free_router',cache=False)
    def test_503_cooldown_skips_unavailable_model_not_provider(self):
        def tr(p,b,k,t):
            self.calls.append((p,b))
            if b['model']==MODELS['flash'][1]:raise ProviderError(503,'temporarily unavailable')
            return reply(p)
        g=self.g(tr=tr)
        with self.assertRaises(GatewayError):self.complete(g,override_model='flash')
        with self.assertRaisesRegex(GatewayError,'not attempted.*cooldown'):
            self.complete(g,override_model='flash')
        self.assertEqual(self.complete(g,override_model='helium').model,MODELS['helium'][1])
        self.assertEqual(len(self.calls),2)
    def test_model_unavailable_fallback_same_provider(self):
        def tr(p,b,k,t):
            self.calls.append((p,b))
            if b['model']==MODELS['glm'][1]:raise ProviderError(404,'not available')
            if p=='google':raise ProviderError(404,'not available')
            return reply(p)
        result=self.complete(self.g(tr=tr))
        self.assertEqual(result.model,MODELS['nemotron'][1])
    def test_google_unbilled_required(self):
        g=self.g({**CONF,'openrouter_key':'','google_unbilled':False})
        with self.assertRaises(GatewayError):self.complete(g)
        self.assertFalse(self.calls)
    def test_visual_goes_only_to_google_and_inline(self):
        result=self.complete(self.g(),'vision',image=PNG)
        p,b,_,_=self.calls[0]
        self.assertEqual(p,'google')
        self.assertEqual(b['input'][1]['mime_type'],'image/png')
        self.assertEqual(base64.b64decode(b['input'][1]['data']),PNG)
        self.assertEqual(result.model,MODELS['flash'][1])
        with self.assertRaises(GatewayError):self.complete(self.g(),'vision',image=PNG,override_model='nemotron')
        with self.assertRaises(GatewayError):self.complete(self.g(),'bulk',image=PNG)
        self.assertEqual(len(self.calls),1)
    def test_shared_cap_and_fallback(self):
        g=self.g()
        with patch.dict(LIMITS,{'openrouter':(2,2),'google':(3,3)}):
            self.complete(g,prompt='one',override_model='glm')
            self.complete(g,prompt='two',override_model='nemotron')
            result=self.complete(g,prompt='three')
            self.assertEqual(result.provider,'google')
            self.assertEqual(g.usage()['openrouter']['requests_24h'],2)
    def test_incomplete_output_never_cached(self):
        def tr(p,b,k,t):
            self.calls.append((p,b))
            if p=='openrouter':return {'choices':[{'finish_reason':'length','message':{'content':'truncated'}}]}
            return {'status':'failed','steps':[]}
        g=self.g(tr=tr)
        with self.assertRaises(GatewayError):self.complete(g)
        with g.connect() as c:self.assertEqual(c.execute('SELECT count(*) FROM cache').fetchone()[0],0)
    def test_validation_and_attempt_limit(self):
        with self.assertRaises(GatewayError):self.complete(self.g(),validate=lambda t:False)
        self.assertEqual(len(self.calls),3)
    def test_cache_does_not_store_key_or_input(self):
        g=self.g();self.complete(g)
        with g.connect() as c:
            dumped='\n'.join(c.iterdump())
        self.assertNotIn('synthetic-or-key',dumped)
        self.assertNotIn('synthetic public copy',dumped)

if __name__=='__main__':unittest.main()
