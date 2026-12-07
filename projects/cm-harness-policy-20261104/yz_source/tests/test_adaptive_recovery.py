import json
import io
import tempfile
import unittest
from unittest.mock import patch
from python.recovery import normalize_role_value
from test_role_upgrade import UpgradeScript, RoleUpgradeTests
from test_runtime import response


class AdaptiveRecoveryTests(RoleUpgradeTests):
    # Reuse only the real bridge setup; inherited legacy cases explicitly use the
    # legacy configuration and remain a separate regression of old semantics.
    def adaptive_agent(self,directory,script,**config):
        return self.agent(directory,script,adaptive_recovery=True,**config)

    def test_multiple_checks_share_current_executed_observation_and_keep_answer(self):
        class Multi(UpgradeScript):
            def __call__(self,payload):
                value=super().__call__(payload)
                if 'active GUI acceptance verifier' in payload['messages'][0]['content']:
                    ctx=json.loads(payload['messages'][1]['content'][0]['text'])
                    return response(json.dumps({'checks':[dict(goal_ids=[o['id']],instruction='Inspect actual visible result',expected=o['predicate']) for o in ctx['obligations']]}))
                if self.calls[-1]['role']=='solver' and self.solver_count==2:
                    return response(value['choices'][0]['message']['content'].replace('Follow route','FINAL_ANSWER_JSON: {"answer":"observed report"}'))
                return value
        with tempfile.TemporaryDirectory() as directory:
            script=Multi();agent,_=self.adaptive_agent(directory,script)
            self.assertNotEqual(self.predict(agent,0)[1],['FAIL'])
            result=self.predict(agent,1)
            self.assertEqual(result[1],['DONE']);self.assertIn('FINAL_ANSWER_JSON',result[0])
            state=agent.bridge.call('snapshot');self.assertEqual(len(state['transitions']),1)
            self.assertTrue(all(c['evidence_ids']==['E1'] for c in state['verification']['checks']))

    def test_bad_critic_check_does_not_terminate_or_falsify_success(self):
        class BadCheck(UpgradeScript):
            def __call__(self,payload):
                value=super().__call__(payload)
                if 'reviewing ONE active GUI verification check' in payload['messages'][0]['content']:
                    return response('{"check_id":"K999","decision":"complete"}')
                return value
        with tempfile.TemporaryDirectory() as directory:
            script=BadCheck(refuse_verification=True);agent,_=self.adaptive_agent(directory,script)
            self.predict(agent,0);result=self.predict(agent,1)
            self.assertNotEqual(result[1],['FAIL']);self.assertNotEqual(result[1],['DONE'])
            state=agent.bridge.call('snapshot');self.assertIsNone(state['halted'])
            self.assertNotEqual(state['verification']['phase'],'verified')

    def test_bad_decomposition_does_not_kill_first_solver_action(self):
        class BadContract(UpgradeScript):
            def __call__(self,payload):
                value=super().__call__(payload)
                call=self.calls[-1]
                if call['role']=='critic' and call['context']['stage']=='plan':return response('{}')
                return value
        with tempfile.TemporaryDirectory() as directory:
            script=BadContract();agent,_=self.adaptive_agent(directory,script)
            self.assertNotEqual(self.predict(agent,0)[1],['FAIL'])
            self.assertEqual(agent.bridge.call('snapshot')['obligations'][0]['predicate'],'inspect desktop')

    def test_financial_request_guard_remains_a_real_stop(self):
        with tempfile.TemporaryDirectory() as directory:
            script=UpgradeScript();agent,meter=self.adaptive_agent(directory,script,max_requests=4)
            self.predict(agent,0);result=self.predict(agent,1)
            self.assertEqual(result[1],['FAIL']);self.assertIn('request limit',result[0])
            self.assertEqual(len(meter.calls),4)


class ProjectionTests(unittest.TestCase):
    def test_stream_provider_error_preserves_classification_without_executing_content(self):
        from python.streaming import read_completion,StreamProviderError
        stream=io.BytesIO(b'data: {"error":{"code":"insufficient_quota","message":"quota empty"}}\n\n')
        with self.assertRaises(StreamProviderError) as caught:read_completion(stream,float('inf'))
        self.assertEqual(caught.exception.detail['code'],'insufficient_quota')

    def test_projection_does_not_repair_or_invent_evidence(self):
        value=dict(check_id='K999',decision='complete',frame_ids=['F999'],evidence_ids=['E999'])
        self.assertEqual(normalize_role_value('critic','check',value),value)

    def test_converter_projection_archives_length_without_dropping_uncertainty_marker(self):
        value=dict(current_state=dict(frame_id='F1',app='a'*200,surface='surface',visible_facts=['x'*500],unknowns=['unknown']),transitions=[],segments=[],extra='ignored')
        result=normalize_role_value('converter',None,value)
        self.assertEqual(set(result),{'current_state','transitions','segments'})
        self.assertLessEqual(len(result['current_state']['app']),160)
        self.assertLessEqual(len(result['current_state']['visible_facts'][0]),400)
        self.assertIn('raw archived',result['current_state']['visible_facts'][0])
        self.assertEqual(result['current_state']['unknowns'],['unknown'])


if __name__=='__main__':unittest.main()
