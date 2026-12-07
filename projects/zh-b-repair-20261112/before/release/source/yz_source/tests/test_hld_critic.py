"""Native OpenCUA parser + real controller, scripted model and raw image fixtures."""
import copy,json,tempfile,unittest
from unittest.mock import patch
from python.suz_agent import SUZAgent
from python.runtime import MeteredClient
from test_runtime import configuration,response
from test_role_upgrade import UpgradeScript
from test_five_roles import screenshot

class HldScript(UpgradeScript):
    def __init__(self,bad=0,mismatch=False):
        super().__init__();self.bad=bad;self.mismatch=mismatch;self.verdicts=[]
    def __call__(self,payload):
        if 'stage=verdict.' in payload['messages'][0]['content']:
            ctx=json.loads(payload['messages'][1]['content'][0]['text']);self.verdicts.append(copy.deepcopy(ctx))
            self.calls.append(dict(role='critic',context=copy.deepcopy(ctx),payload=copy.deepcopy(payload)))
            if self.bad:self.bad-=1;return response('{}')
            audit=dict(decision='supported',target='desktop',requested_effect='inspect desktop',observed_effect='fixture',
                equivalent=True,unverified=[],frame_ids=[ctx['frame_id']],reason='scripted visual interpretation')
            checks=ctx['verification']['checks'];assess=[]
            for o in ctx['obligations']:
                relevant=[c for c in checks if o['id'] in c['goal_ids']]
                assess.append(dict(id=o['id'],status='met',basis='visible_result',frame_ids=[ctx['frame_id']],
                    check_ids=[c['id'] for c in relevant],evidence_ids=list(dict.fromkeys(e for c in relevant for e in c['evidence_ids'])),reason='fixture'))
            if self.mismatch:
                assess[-1].update(status='unknown',next_step='Inspect exact desktop target')
                audit.update(decision='inspect',equivalent=False,unverified=['target'],next_step='Inspect target')
            return response(json.dumps(dict(decision='insufficient' if self.mismatch else 'accept',task_audit=audit,assessments=assess)))
        result=super().__call__(payload)
        # Keep requesting completion to stress duplicate suppression after a failed review.
        if self.calls[-1]['role']=='solver' and self.solver_count>=2:
            return response('## Thought:\nDone\n## Action:\nFinish\n```python\ncomputer.terminate(status="success")\n```')
        return result

class HldCriticTests(unittest.TestCase):
    def agent(self,folder,script,**overrides):
        cfg=configuration();cfg.update(hld_critic=True,active_verification=True,adaptive_recovery=True,
            semantic_completion_audit=True,route_feedback=True,monitor_every=99,route_window=99,**overrides)
        meter=MeteredClient(cfg,folder,sender=script);a=SUZAgent(cfg,folder,client=meter);self.addCleanup(a.close);return a,meter
    def step(self,a,n=0):
        with patch('urllib.request.urlopen',side_effect=AssertionError('no external model calls')):
            r=a.predict('inspect desktop',{'screenshot':screenshot(n)})
        a.record_feedback('unknown','synthetic GUI receipt');return r
    def test_normal_completion_uses_plan_and_one_verdict_with_all_calls_metered(self):
        with tempfile.TemporaryDirectory() as f:
            s=HldScript();a,m=self.agent(f,s);self.step(a);r=self.step(a,1)
            self.assertEqual(r[1],['DONE']);self.assertEqual(len(s.verdicts),1)
            stages=[c['context']['stage'] for c in s.calls if c['role']=='critic']
            self.assertEqual(stages,['plan','verify','verdict'])
            self.assertEqual(len(m.calls),len(s.calls))
    def test_one_format_retry_reuses_identical_evidence_without_new_checks(self):
        with tempfile.TemporaryDirectory() as f:
            s=HldScript(bad=1);a,m=self.agent(f,s);self.step(a);r=self.step(a,1)
            self.assertEqual(r[1],['DONE']);self.assertEqual(len(s.verdicts),2)
            self.assertEqual(s.verdicts[0],s.verdicts[1])
            self.assertEqual(len(a.bridge.call('snapshot')['transitions']),1)
            self.assertEqual(sum(c['role']=='critic' and c['context']['stage']=='verify' for c in s.calls),1)
    def test_repeated_invalid_verdict_releases_planner_and_blocks_wait_loop(self):
        with tempfile.TemporaryDirectory() as f:
            s=HldScript(bad=100);a,m=self.agent(f,s);self.step(a);self.step(a)
            state=a.bridge.call('snapshot');checks=copy.deepcopy(state['verification']['checks'])
            self.assertEqual(state['verification']['phase'],'review_unavailable')
            self.assertTrue(any(c['role']=='planner' and c['context']['critic_control']['blocked'] for c in s.calls))
            for _ in range(4):self.assertNotEqual(self.step(a)[1],['DONE'])
            self.assertEqual(len(s.verdicts),2)
            self.assertEqual(a.bridge.call('snapshot')['verification']['checks'],checks)
            self.assertIsNone(a.bridge.call('snapshot')['halted'])
    def test_unresolved_target_never_submits_even_with_solver_done(self):
        with tempfile.TemporaryDirectory() as f:
            s=HldScript(mismatch=True);a,m=self.agent(f,s);self.step(a);r=self.step(a)
            self.assertNotEqual(r[1],['DONE'])
            self.assertFalse(a.bridge.call('snapshot')['review']['accepted'])
            self.assertEqual(len(s.verdicts),1)
    def test_budget_exhaustion_during_verdict_does_not_bypass_gate(self):
        with tempfile.TemporaryDirectory() as f:
            s=HldScript();a,m=self.agent(f,s,max_requests=6);self.step(a);r=self.step(a,1)
            self.assertNotEqual(r[1],['DONE']);self.assertLessEqual(len(m.calls),6)
            self.assertNotEqual(a.bridge.call('snapshot')['verification']['phase'],'verified')
