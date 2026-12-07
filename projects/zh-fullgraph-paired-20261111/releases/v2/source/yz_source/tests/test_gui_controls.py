"""Real local Python/Node/native-parser integration, with scripted model outputs."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from python.gui_controls import control_request
from python.route_actions import action_operations
from python.runtime import MeteredClient
from python.suz_agent import SUZAgent
from test_runtime import configuration, response
from test_five_roles import screenshot
from test_hld_critic import HldScript


def native(command):
    return '## Thought:\nInspect the task\n## Action:\nAct\n```python\n' + command + '\n```'


def control(value):
    return 'KAM_CONTROL_JSON: ' + json.dumps(value)


def solver_context(payload):
    for message in reversed(payload['messages']):
        if not isinstance(message['content'],list):continue
        for part in reversed(message['content']):
            if part.get('type') != 'text':continue
            start = part.get('text','').find('{"task_id":')
            if start >= 0:return json.loads(part['text'][start:])
    raise AssertionError('Missing real solver context')


class ControlScript(HldScript):
    def __init__(self, outputs=(), experiment=False, goals=False):
        super().__init__()
        self.outputs = list(outputs)
        self.experiment, self.goals = experiment, goals
        self.solver_contexts = []

    def __call__(self, payload):
        fixture_payload=copy.deepcopy(payload)
        while len(fixture_payload['messages'])>2 and not isinstance(fixture_payload['messages'][-1]['content'],list):
            fixture_payload['messages']=fixture_payload['messages'][:-2]
        result = super().__call__(fixture_payload)
        call = self.calls[-1]
        call['payload']=copy.deepcopy(payload)
        if call['role'] == 'solver':
            ctx = solver_context(payload)
            self.solver_contexts.append(copy.deepcopy(ctx))
            item = self.outputs[self.solver_count-1] if self.solver_count <= len(self.outputs) else native('pyautogui.scroll(-2)')
            return response(item(ctx) if callable(item) else item)
        value = json.loads(result['choices'][0]['message']['content'])
        ctx = call['context']
        if call['role'] == 'planner':
            active = ctx['planner']['active_route']
            if active:
                ids = list(ctx.get('control_events',{}))[-3:] or [eid for eid,e in ctx['evidence'].items() if e['semanticRoute']==active['id']][-1:]
                value.update(new_routes=[], evidence_ids=ids,
                    evaluations=[dict(route_id=r['id'],suitability=.9 if r['id']==active['id'] else .1,
                                      disposition='retain',reason='repair protocol',evidence_ids=ids) for r in ctx['retained_routes']],
                    execution_decision=dict(kind='local_repair',reason='fix concrete proposal',next_step='Inspect using literal GUI action',evidence_ids=ids))
                if ctx.get('diagnosis_required'):
                    value['diagnosis']={'alternatives':[dict(hypothesis='proposal invalid',check='inspect control',difference='use literal operation',evidence_ids=ids)]}
            elif self.experiment or self.goals:
                update = {}
                if self.goals:
                    update.update(objects=[dict(id='desktop',label='desktop',value='fixture',frame_id=ctx['frame_id'])],
                        subgoals=[dict(id='S1',description='inspect desktop',expected='desktop visible',depends_on=[],
                                      object_ids=['desktop'],obligation_ids=['G0'],temporal_scope='final_state')])
                if self.experiment:
                    update['experiment']=dict(hypothesis='native click accepted',supports='success receipt',refutes='failure receipt',
                        action_pattern=[dict(op='click')],max_actions=2,measurement=dict(kind='receipt',supports='success',refutes='failure'))
                value['hld_update']=update
        if call['role']=='monitor' and self.goals:
            g=ctx['hld_controls']['subgoals']['goals']['S1'];latest=ctx['latest_transition_id'];e=ctx['evidence'][latest]
            value['hld_update']=dict(objects=[dict(id='desktop',label='desktop',value='fixture',frame_id=ctx['frame_id'])],
                goal_reviews=[dict(id='S1',revision=g['revision'],status='observed',reason='synthetic visual fixture',
                                   evidence_ids=[latest],frame_ids=e['frame_ids'])])
        return response(json.dumps(value))


class GUIControlsTests(unittest.TestCase):
    def agent(self, root, script, **overrides):
        cfg=configuration()
        cfg.update(hld_controls=True,route_execution=True,structured_context=True,hld_critic=True,
                   active_verification=True,adaptive_recovery=True,reliable_evidence=True,
                   semantic_completion_audit=True,route_feedback=True,monitor_every=99,route_window=99)
        cfg.update(overrides)
        meter=MeteredClient(cfg,root,sender=script)
        agent=SUZAgent(cfg,root,client=meter)
        self.addCleanup(agent.close)
        return agent,meter

    def step(self, agent, n=0, receipt='success'):
        with patch('urllib.request.urlopen',side_effect=AssertionError('No live calls in offline tests')):
            result=agent.predict('inspect desktop',{'screenshot':screenshot(n)})
        agent.record_feedback(receipt,'scripted native receipt')
        return result

    def test_control_envelopes_are_exact_json_and_cannot_mix_native_code(self):
        self.assertEqual(control_request(control({'action':'history','request':{'id':'E1'}}))['action'],'history')
        self.assertIsNone(control_request(native('pyautogui.write("KAM_CONTROL_JSON:")')))
        for output in ['KAM_CONTROL_JSON: {}','KAM_CONTROL_JSON: []',
                       control({'action':'history','request':{'id':'E1'}})+'\npyautogui.click(1,1)',
                       control({'action':'reject','reason':'forged control event'})]:
            with self.subTest(output=output),self.assertRaises(ValueError):control_request(output)

    def test_keyword_scroll_trace_keeps_scroll_amount_separate_from_pointer_coordinates(self):
        trace=action_operations(['pyautogui.scroll(clicks=-2,x=10,y=20)'])
        self.assertEqual(trace[0]['args'],[-2])
        self.assertEqual(trace[0]['kwargs'],dict(clicks=-2,x=10,y=20))

    def test_solver_history_retrieval_does_not_create_actions_or_observations(self):
        script=ControlScript([native('pyautogui.click(280,140)'),control({'action':'history','request':{'id':'E1','limit':80}}),
                              native('pyautogui.scroll(-2)')])
        with tempfile.TemporaryDirectory() as root:
            agent,meter=self.agent(root,script)
            self.step(agent);result=self.step(agent,1)
            self.assertNotEqual(result[1],['FAIL'],result)
            snap=agent.bridge.call('snapshot')
            self.assertEqual(len(snap['transitions']),1)
            self.assertEqual(len(agent.actions),2)
            self.assertEqual(script.solver_contexts[-1]['hld_controls']['history']['next_offset'],80)
            self.assertEqual(len(meter.calls),len(script.calls))

    def test_rejected_metadata_replans_on_same_frame_then_executes_without_fake_evidence(self):
        bad=control({'action':'update','value':{'invented':True}})
        script=ControlScript([bad,bad,bad,native('pyautogui.scroll(-2)')])
        with tempfile.TemporaryDirectory() as root:
            agent,meter=self.agent(root,script)
            result=self.step(agent)
            self.assertNotEqual(result[1],['FAIL'],result)
            snap=agent.bridge.call('snapshot')
            self.assertEqual(len(snap['transitions']),0)
            self.assertEqual(snap['guiControls']['clock']['rejections'],3)
            self.assertEqual(snap['planner']['active'],'D1')
            self.assertEqual(len(script.role_calls('planner')),2)
            self.assertEqual(snap['guiControls']['clock']['executions'],1)
            self.assertEqual(len(meter.calls),len(script.calls))

    def test_three_bad_native_proposals_recover_instead_of_stopping_after_two(self):
        bad=native('pyautogui.click(x=unknown,y=20)')
        script=ControlScript([bad,bad,bad,native('pyautogui.scroll(-2)')])
        with tempfile.TemporaryDirectory() as root:
            agent,_=self.agent(root,script,external_vlm_adapter=True)
            result=self.step(agent)
            self.assertNotEqual(result[1],['FAIL'],result)
            snap=agent.bridge.call('snapshot')
            self.assertGreaterEqual(snap['guiControls']['clock']['rejections'],3)
            self.assertEqual(len(agent.actions),1)
            self.assertEqual(len(snap['evidence']),0)

    def test_repeated_completion_refusals_recover_and_produce_real_inspection(self):
        done=native('computer.terminate(status="success")')
        script=ControlScript([native('pyautogui.click(280,140)'),done,done,done,done,native('pyautogui.scroll(-2)')])
        script.bad=2
        with tempfile.TemporaryDirectory() as root:
            agent,_=self.agent(root,script)
            self.step(agent)
            result=self.step(agent)
            self.assertNotEqual(result[1],['FAIL'],result)
            self.assertNotEqual(result[1],['WAIT'],result)
            self.assertNotEqual(result[1],['DONE'],result)
            snap=agent.bridge.call('snapshot')
            self.assertIsNone(snap['halted']);self.assertGreaterEqual(snap['guiControls']['clock']['rejections'],3)
            self.assertEqual(len(snap['transitions']),1)

    def test_native_guard_prevents_failed_replay_and_solver_selects_another_action(self):
        command=native('pyautogui.click(280,140)')
        script=ControlScript([command,command,native('pyautogui.scroll(-2)')])
        with tempfile.TemporaryDirectory() as root:
            agent,_=self.agent(root,script)
            self.step(agent,receipt='failure');result=self.step(agent)
            self.assertTrue(any('scroll' in a for a in result[1]),result)
            snap=agent.bridge.call('snapshot')
            self.assertEqual(len(snap['transitions']),1)
            self.assertEqual(snap['guiControls']['clock']['rejections'],1)
            self.assertEqual(len(agent.actions),2)

    def test_initial_planner_subgoals_monitor_observation_and_experiment_followup_use_actual_bridge(self):
        decision=lambda ctx:control({'action':'update','value':{'result_decision':dict(
            result_id=ctx['hld_controls']['experiments'][-1]['id'],action='verify',reason='Inspect effect after accepted dispatch')}})
        script=ControlScript([native('pyautogui.click(280,140)'),decision,native('pyautogui.scroll(-2)')],experiment=True,goals=True)
        with tempfile.TemporaryDirectory() as root:
            agent,meter=self.agent(root,script,monitor_every=1)
            self.step(agent);result=self.step(agent,1)
            self.assertNotEqual(result[1],['FAIL'],result)
            snap=agent.bridge.call('snapshot')
            self.assertEqual(snap['guiControls']['goals']['S1']['status'],'observed')
            self.assertEqual(snap['guiControls']['experiments'][0]['status'],'supported')
            self.assertEqual(snap['pendingAction']['action']['result_decision']['result_id'],'X1')
            self.assertIsNone(snap['review'])
            self.assertEqual(len(meter.calls),len(script.calls))

    def test_unresolved_recovery_still_obeys_shared_request_budget(self):
        bad=control({'action':'update','value':{'invalid':True}})
        script=ControlScript([bad]*30)
        with tempfile.TemporaryDirectory() as root:
            agent,meter=self.agent(root,script,max_requests=12)
            result=self.step(agent)
            self.assertEqual(result[1],['FAIL'])
            self.assertIn('request limit',result[2]['suz_status'].lower())
            self.assertEqual(len(meter.calls),12)
            snap=agent.bridge.call('snapshot');self.assertEqual(len(snap['evidence']),0)

    def test_feature_rejects_incompatible_python_execution_mode(self):
        with tempfile.TemporaryDirectory() as root:
            cfg=configuration();cfg.update(hld_controls=True)
            with self.assertRaisesRegex(ValueError,'HLD Critic'):SUZAgent(cfg,root,client=MeteredClient(cfg,root,sender=lambda _:response()))


if __name__=='__main__':unittest.main()
