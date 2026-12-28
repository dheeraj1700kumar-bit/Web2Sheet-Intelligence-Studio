import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
import engine
import workflow
import research_agent as agent
import creative_engine
import winning_ads
from ai_gateway import Result
from test_workflow import row,Q

class AgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=Path(self.tmp.name)/'research.sqlite'
        engine.ingest(self.db,[row('123456',text='Pet hair remover. See how to use it. Buy now.'),row('234567',text='Pet hair remover. Watch how to use it.'),row('345678',country='US')])
        self.rows=winning_ads.load_snapshot(self.db)
        self.captured,_=winning_ads.select_latest(self.rows,Q,'IN')
        self.creative=creative_engine.analyze(self.rows,Q,'IN')
    def tearDown(self):self.tmp.cleanup()
    def execute(self,**args):
        return agent.execute(self.db,Q,'IN',self.creative,{},self.captured,[],**args)
    def candidate(self):
        _,pool,*_=agent.collect(Q,'IN',self.creative,{},self.captured,[])
        self.assertTrue(pool)
        return {'title':'Everyday routine','angle':pool[0]['angles'][0],'evidence_refs':[pool[0]['ref']],
                'hook':'A fresh look at the daily routine','visual_direction':'Create an original overhead tabletop scene with the item in ordinary use',
                'hypothesis':'A clear scene may attract attention','variable':'headline','variant_a':'Open with a routine-led headline','variant_b':'Open with a task-led headline','metric':'CTR'}
    def test_local_scope_and_memory(self):
        factory=Mock()
        r=self.execute(gateway_factory=factory)
        factory.assert_not_called();self.assertEqual(r['status'],'local_only')
        self.assertEqual(r['stats']['saved_ads'],2);self.assertEqual(r['stats']['distinct_copy_groups'],2)
        self.assertEqual(len(r['tasks']),8)
        self.assertTrue(all(x['percent_of_groups']==100*x['copy_groups']/2 for x in r['stats']['angles']))
        self.assertEqual(agent.memory_summary(self.db,Q,'IN')['prior_runs'],1)
        self.assertEqual(agent.memory_summary(self.db,Q,'US')['prior_runs'],0)
        agent.add_feedback(self.db,Q,'IN',r['run_id'],'needs_revision','visual')
        self.assertEqual(agent.memory_summary(self.db,Q,'IN')['focus_preferences'],{'visual':1})
        with self.assertRaises(ValueError):agent.add_feedback(self.db,Q,'US',r['run_id'],'helpful','visual')
    def test_revision_and_private_evidence(self):
        good=self.candidate();bad=dict(good,hook='Guaranteed 100% success',evidence_refs=['FAKE'])
        gateway=Mock()
        gateway.complete.side_effect=[Result('test-free','mock',json.dumps({'concepts':[bad]}),attempts=1),Result('test-free','mock',json.dumps({'concepts':[good]}),attempts=1)]
        first=self.execute()
        agent.add_feedback(self.db,Q,'IN',first['run_id'],'needs_revision','visual')
        r=self.execute(cloud_approved=True,gateway_factory=lambda:gateway)
        self.assertEqual(r['status'],'checked_draft');self.assertEqual(len(r['concepts']),1)
        self.assertEqual(len(r['evaluations']),2);self.assertTrue(r['evaluations'][0]['issues']);self.assertFalse(r['evaluations'][1]['issues'])
        calls=gateway.complete.call_args_list
        self.assertEqual([x.kwargs['max_attempts'] for x in calls],[2,1])
        prompt=calls[0].args[2]
        self.assertIn('visual',prompt);self.assertNotIn('123456',prompt);self.assertNotIn('Example',prompt);self.assertNotIn('facebook.com',prompt);self.assertNotIn('Buy now',prompt)
    def test_rejected_or_unavailable(self):
        gateway=Mock();gateway.complete.return_value=Result('test','mock','Not JSON')
        r=self.execute(cloud_approved=True,gateway_factory=lambda:gateway)
        self.assertEqual(r['status'],'rejected');self.assertEqual(r['concepts'],[])
        gateway.complete.side_effect=RuntimeError('SECRET')
        r=self.execute(cloud_approved=True,gateway_factory=lambda:gateway)
        self.assertEqual(r['status'],'provider_unavailable');self.assertNotIn('SECRET',json.dumps(r))
    def test_sample_size(self):
        r=agent.sample_size(2,0.5)
        self.assertTrue(13000<r['per_variant']<15000)
        self.assertEqual(r['total'],2*r['per_variant'])
        self.assertGreater(agent.sample_size(2,.25)['per_variant'],r['per_variant'])
        for b,d in [(0,.5),(99,2),(2,0),(float('nan'),1)]:
            with self.assertRaises(ValueError):agent.sample_size(b,d)
    def test_workflow(self):
        f=workflow.run(self.db,Q,'IN',agent=True,progress=lambda _:None)
        p=json.loads((f/'strategy.json').read_text())
        self.assertEqual(p['agent']['status'],'local_only')
        self.assertEqual(p['agent']['stats']['saved_ads'],2)
        self.assertTrue((f/'index.html').exists())
if __name__=='__main__':unittest.main()
