import json,tempfile,unittest
from unittest.mock import patch
from python.goal_policy import answer_contract,validate_deliverable,validate_contract_review,validate_failure_review
from python.answer_artifact import proposed_answer
from python.suz_agent import SUZAgent
from python.runtime import MeteredClient,ControllerBridge
from test_runtime import configuration,response
from test_five_roles import screenshot
import base64

class GoalPolicyTests(unittest.TestCase):
    def test_numeric_contract_uses_only_explicit_public_format_without_fixing_value(self):
        task='Return the elapsed duration as a single number in seconds, rounded to the nearest integer.'
        for v in [0,-3,2468,'2468']:
            a=dict(task_type='RETRIEVE',status='SUCCESS',retrieved_data=[v]);before=json.dumps(a)
            self.assertEqual(validate_deliverable(a,task)['kind'],'integer');self.assertEqual(json.dumps(a),before)
        for v in ['2468 seconds','2468 (explanation)','2,468',True,None,'2.5',float('inf')]:
            with self.subTest(v=v),self.assertRaises(ValueError):validate_deliverable(dict(task_type='RETRIEVE',status='SUCCESS',retrieved_data=[v]),task)
        free='List each package name and its disk usage with units.'
        self.assertEqual(answer_contract(free)['kind'],'unconstrained')
        self.assertEqual(validate_deliverable({'retrieved_data':['3.5 MB']},free)['kind'],'unconstrained')
        for vals in [[],[1,2]]:
            with self.assertRaises(ValueError):validate_deliverable(dict(task_type='RETRIEVE',status='SUCCESS',retrieved_data=vals),task)

    def test_ambiguous_duplicate_envelopes_are_not_silently_selected(self):
        raw='FINAL_ANSWER_JSON: '+json.dumps(dict(task_type='RETRIEVE',status='SUCCESS',retrieved_data=['17']))
        with self.assertRaises(ValueError):proposed_answer(raw+'\n'+raw)

    def test_contract_reviewer_cannot_invent_quotes_or_claims_of_completion(self):
        task='Open the account settings. I may change my profile later.'
        item=dict(id='G1',quote='Open the account settings',predicate='Settings page open',evidence_requirement='Page header',temporal_scope='final_state')
        review=dict(decision='revise',reason='Future intention is contextual',obligations=[item])
        self.assertEqual(validate_contract_review(review,task),[item])
        with self.assertRaises(ValueError):validate_contract_review({**review,'obligations':[{**item,'quote':'change the profile now'}]},task)
        with self.assertRaises(ValueError):validate_failure_review(dict(decision='fail',goal_status='unknown',blocker_type='uncertain',reason='guess',next_step='stop',frame_ids=['F0'],evidence_ids=[]),'F0',set())

    def test_failure_review_is_metered_and_gates_the_actual_node_controller(self):
        cfg=configuration();cfg.update(goal_policy_v061=True,mode='suz',hld_critic=True,planner_contract=True,
            reliable_evidence=True,active_verification=True,adaptive_recovery=True,hld_controls=True)
        for decision in ['continue','complete','fail']:
            with self.subTest(decision=decision),tempfile.TemporaryDirectory() as root:
                def send(payload):
                    self.assertIn("Critic reviewing a Solver's proposed FAIL",payload['messages'][0]['content'])
                    d=json.loads(payload['messages'][1]['content'][0]['text']);self.assertNotIn('official_score',d)
                    return response(json.dumps(dict(decision=decision,goal_status='met' if decision=='complete' else 'unmet',blocker_type='irreducible' if decision=='fail' else 'recoverable',reason='fixture observation',next_step='inspect original goal',frame_ids=[d['frame_id']],evidence_ids=[])))
                a=SUZAgent(cfg,root,client=MeteredClient(cfg,root,sender=send));self.addCleanup(a.close)
                a.instruction='Open account settings';a.bridge=ControllerBridge(root,'test',a.instruction,cfg)
                a.bridge.call('observe',value={'base64':base64.b64encode(screenshot()).decode()})
                with patch.object(a,'_role',return_value=False):ok=a._review_solver_failure('FAIL',{'thought':'untrusted failure'})
                self.assertEqual(ok,decision=='fail');self.assertEqual(len(a.client.calls),1)
                self.assertEqual(a.bridge.call('propose',value={'actions':['FAIL']})['allowed'],decision=='fail')
                self.assertIsNone(a.bridge.call('snapshot')['halted'])
                self.assertGreater(a.client.spent,0)

    def test_reviewed_contract_is_frozen_only_after_metered_critic_removes_added_goal(self):
        cfg=configuration();cfg.update(goal_policy_v061=True,mode='suz',hld_critic=True,planner_contract=True,
            reliable_evidence=True,active_verification=True,adaptive_recovery=True,hld_controls=True)
        instruction='Open the account settings. I may change my profile later.'
        row=dict(id='G1',quote='Open the account settings',predicate='Account settings open',evidence_requirement='Page identity visible',temporal_scope='final_state',evidence_type='visual')
        with tempfile.TemporaryDirectory() as root:
            def send(payload):
                d=json.loads(payload['messages'][1]['content'][0]['text'])
                self.assertEqual(d['original_task'],instruction)
                self.assertEqual(len(d['untrusted_candidate']['obligations']),2)
                return response(json.dumps(dict(decision='revise',reason='Future profile change is motivation',obligations=[row])))
            a=SUZAgent(cfg,root,client=MeteredClient(cfg,root,sender=send));self.addCleanup(a.close)
            a.bridge=ControllerBridge(root,'test',instruction,cfg)
            a.bridge.call('observe',value={'base64':base64.b64encode(screenshot()).decode()})
            ctx=a.bridge.call('context',role='planner',stage='contract');images=ctx.pop('images')
            reviewed=a._review_public_contract({'obligations':[row,{**row,'id':'G2','predicate':'Profile changed'}]},ctx,images)
            a.bridge.call('apply',role='planner',stage='contract',value=reviewed)
            state=a.bridge.call('snapshot');self.assertEqual(len(state['obligations']),2)
            self.assertEqual(state['contractVersion']['version'],2);self.assertEqual(len(a.client.calls),1)

if __name__=='__main__':unittest.main()
