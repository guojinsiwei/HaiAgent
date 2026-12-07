"""Real bridge/native-parser closed loops with scripted models; no live API."""
import copy
import json
import tempfile
import unittest
from unittest.mock import patch

from python.runtime import MeteredClient
from python.suz_agent import SUZAgent
from python.actions import has_inspection_action
from test_runtime import configuration, response
from test_five_roles import ScriptedRoles, screenshot


class UpgradeScript(ScriptedRoles):
    def __init__(self, bad_planner=0, refuse_verification=False):
        super().__init__(done_after=2)
        self.bad_planner=bad_planner
        self.refuse_verification=refuse_verification

    def __call__(self,payload):
        if 'reviewing ONE active GUI verification check' in payload['messages'][0]['content']:
            ctx=json.loads(payload['messages'][1]['content'][0]['text']);active=ctx['verification']['active_check']
            self.calls.append(dict(role='critic',context=copy.deepcopy(ctx),payload=copy.deepcopy(payload)))
            return response(json.dumps(dict(check_id=active['id'],decision='complete',reason='visible expected state',
                frame_ids=[ctx['frame_id']],evidence_ids=active['evidence_ids'][-1:])))
        if 'active GUI acceptance verifier' in payload['messages'][0]['content']:
            ctx=json.loads(payload['messages'][1]['content'][0]['text'])
            self.calls.append(dict(role='critic',context=copy.deepcopy(ctx),payload=copy.deepcopy(payload)))
            return response(json.dumps({'checks':[dict(goal_ids=[o['id'] for o in ctx['obligations']],
                instruction='Inspect the visible document title without submitting or editing',expected='same intended document remains visible')]}))
        value=super().__call__(payload);call=self.calls[-1]
        if call['role']=='planner':
            if self.bad_planner:
                self.bad_planner-=1;return response('{}')
            ctx=call['context'];parsed=json.loads(value['choices'][0]['message']['content'])
            if ctx.get('route_feedback_required'):
                active=ctx['planner']['active_route']['id']
                ids=[eid for eid,r in ctx['evidence'].items() if r.get('semanticRoute')==active]
                parsed['route_feedback']=dict(route_id=active,outcome='unknown',reason='fixture makes no capability claim',
                    evidence_ids=ids[-1:],checks=[dict(goal_id='G0',status='unknown',reason='fixture only')])
            return response(json.dumps(parsed))
        if call['role']=='critic' and call['context']['stage']=='review':
            parsed=json.loads(value['choices'][0]['message']['content']);checks=call['context']['verification']['checks']
            for a in parsed['assessments']:
                relevant=[c for c in checks if a['id'] in c['goal_ids']]
                a.update(check_ids=[c['id'] for c in relevant],evidence_ids=list(dict.fromkeys(e for c in relevant for e in c['evidence_ids'])))
            return response(json.dumps(parsed))
        if call['role']=='solver' and self.refuse_verification and self.solver_count>=3:
            return response('## Thought:\nDone\n## Action:\nFinish\n```python\ncomputer.terminate(status="success")\n```')
        if call['role']=='solver':
            for part in payload['messages'][-1]['content']:
                if part.get('type')!='text':continue
                text=part.get('text','');start=text.find('{"task_id":')
                try:ctx=json.loads(text[start:] if start>=0 else text)
                except ValueError:continue
                active=ctx.get('verification',{}).get('active_check') if isinstance(ctx,dict) else None
                if active and any(int(e[1:])>active['last_review_step'] for e in active['evidence_ids']):
                    return response('## Thought:\nRequest check review\n## Action:\nInspect complete\n```python\ncomputer.terminate(status="success")\n```')
        return value


class RoleUpgradeTests(unittest.TestCase):
    def agent(self,directory,script,**overrides):
        cfg=configuration();cfg.update(active_verification=True,route_feedback=True,
            semantic_completion_audit=True,monitor_every=99,route_window=99);cfg.update(overrides)
        meter=MeteredClient(cfg,directory,sender=script)
        agent=SUZAgent(cfg,directory,client=meter);self.addCleanup(agent.close)
        return agent,meter

    def predict(self,agent,n):
        with patch('urllib.request.urlopen',side_effect=AssertionError('no network')):
            value=agent.predict('inspect desktop',{'screenshot':screenshot(n),'accessibility_tree':'SECRET_DOM'})
        agent.record_feedback('unknown','scripted environment returned a fresh screenshot')
        return value

    def test_done_runs_actual_gui_check_then_accepts_new_evidence_and_preserves_answer(self):
        class AnswerScript(UpgradeScript):
            def __call__(self,payload):
                result=super().__call__(payload)
                if self.calls[-1]['role']=='solver' and self.solver_count==2:
                    result=response(result['choices'][0]['message']['content'].replace('Follow route','FINAL_ANSWER_JSON: {"answer":"document inspected"}'))
                return result
        with tempfile.TemporaryDirectory() as directory:
            script=AnswerScript();agent,meter=self.agent(directory,script)
            self.assertEqual(self.predict(agent,0)[1],['pyautogui.click(280, 140)'])
            second=self.predict(agent,1)
            self.assertEqual(second[1],['pyautogui.click(280, 140)'])
            self.assertEqual(second[2]['suz_status'],'needs_verification')
            final=self.predict(agent,2)
            self.assertEqual(final[1],['DONE'])
            self.assertIn('FINAL_ANSWER_JSON: {"answer":"document inspected"}',final[0])
            state=agent.bridge.call('snapshot')
            self.assertEqual(state['verification']['phase'],'verified')
            self.assertEqual(state['verification']['checks'][0]['evidence_ids'],['E2'])
            self.assertFalse(any(t['action']['arguments']['command']=='WAIT' for t in state['transitions']))
            self.assertEqual([x['context']['stage'] for x in script.role_calls('critic')],['plan','verify','check','audit','review'])
            self.assertEqual(len(meter.calls),sum(len(script.role_calls(r)) for r in ['solver','converter','planner','monitor','critic']))
            self.assertTrue(all(x['status']=='settled' for x in meter.calls.values()))
            self.assertNotIn('SECRET_DOM',json.dumps(script.calls))

    def test_planner_gets_one_metered_repair_without_restarting_other_roles(self):
        with tempfile.TemporaryDirectory() as directory:
            script=UpgradeScript(bad_planner=1);agent,meter=self.agent(directory,script)
            self.assertNotEqual(self.predict(agent,0)[1],['FAIL'])
            self.assertEqual(len(script.role_calls('planner')),2)
            self.assertEqual(len(script.role_calls('converter')),1)
            self.assertEqual(sum(x['role']=='planner' for x in meter.calls.values()),2)
            self.assertIsNotNone(agent.bridge.call('snapshot')['planner']['active'])

    def test_repeated_done_cannot_bypass_active_check_or_turn_into_automatic_wait(self):
        with tempfile.TemporaryDirectory() as directory:
            script=UpgradeScript(refuse_verification=True);agent,_=self.agent(directory,script)
            self.predict(agent,0);result=self.predict(agent,1)
            self.assertEqual(result[1],['FAIL'])
            self.assertIn('bounded requery',result[0])
            state=agent.bridge.call('snapshot')
            self.assertNotEqual(state['verification']['phase'],'verified')
            self.assertFalse(state['verification']['checks'][0]['evidence_ids'])

    def test_failed_planner_repair_stays_degraded_without_new_route(self):
        with tempfile.TemporaryDirectory() as directory:
            script=UpgradeScript(bad_planner=2);agent,_=self.agent(directory,script)
            self.predict(agent,0);state=agent.bridge.call('snapshot')
            self.assertIsNone(state['planner']['active'])
            self.assertEqual(state['planner']['pending']['kind'],'initial')
            self.assertFalse(any(x['type']=='semantic_route_switched' for x in state['events']))

    def test_request_budget_can_stop_verification_without_an_unmetered_check_or_accept(self):
        with tempfile.TemporaryDirectory() as directory:
            script=UpgradeScript();agent,meter=self.agent(directory,script,max_requests=5)
            self.predict(agent,0);result=self.predict(agent,1)
            self.assertEqual(result[1],['FAIL']);self.assertIn('request limit',result[0])
            self.assertEqual(len(meter.calls),5)
            self.assertNotEqual(agent.bridge.call('snapshot')['verification']['phase'],'verified')

    def test_rejected_verification_returns_actual_failure_to_planner_then_reverifies(self):
        class FailFirstAudit(UpgradeScript):
            audits=0
            def __call__(self,payload):
                result=super().__call__(payload);call=self.calls[-1]
                if call['role']=='critic' and call['context']['stage']=='audit':
                    self.audits+=1
                    if self.audits==1:
                        self.done_after=6
                        return response(json.dumps(dict(decision='mismatch',target='wrong document',requested_effect='intended document',
                            observed_effect='another document',equivalent=False,unverified=['target identity'],
                            frame_ids=[call['context']['frame_id']],reason='wrong target visible',next_step='Inspect and select intended document')))
                return result
        with tempfile.TemporaryDirectory() as directory:
            script=FailFirstAudit();agent,_=self.agent(directory,script)
            self.predict(agent,0);self.predict(agent,1)
            third=self.predict(agent,2)
            self.assertNotEqual(third[1],['DONE']);self.assertNotEqual(third[1],['WAIT'])
            state=agent.bridge.call('snapshot')
            self.assertTrue(any(e['type']=='verification_rejected' for e in state['events']))
            self.predict(agent,3);self.assertEqual(self.predict(agent,4)[1],['DONE'])
            state=agent.bridge.call('snapshot');self.assertEqual(state['verification']['round'],2)
            self.assertEqual(state['verification']['checks'][0]['evidence_ids'],['E4'])

    def test_multistep_check_keeps_same_round_until_expected_state_is_confirmed(self):
        class ContinueCheck(UpgradeScript):
            check_reviews=0
            def __call__(self,payload):
                result=super().__call__(payload)
                if 'reviewing ONE active GUI verification check' in payload['messages'][0]['content']:
                    self.check_reviews+=1
                    if self.check_reviews==1:
                        value=json.loads(result['choices'][0]['message']['content'])
                        value.update(decision='continue',reason='only dialog opened; target title still hidden',
                            next_step='Select intended document and inspect its title')
                        return response(json.dumps(value))
                return result
        with tempfile.TemporaryDirectory() as directory:
            script=ContinueCheck();agent,_=self.agent(directory,script)
            self.predict(agent,0);self.predict(agent,1)
            result=self.predict(agent,2)
            self.assertEqual(result[1],['pyautogui.click(280, 140)'])
            state=agent.bridge.call('snapshot')['verification']
            self.assertEqual(state['round'],1);self.assertEqual(state['phase'],'verifying')
            self.assertEqual(state['checks'][0]['evidence_ids'],['E2'])
            self.assertIn('Select intended document',state['checks'][0]['instruction'])
            self.assertEqual(self.predict(agent,3)[1],['DONE'])
            state=agent.bridge.call('snapshot')['verification']
            self.assertEqual(state['round'],1);self.assertEqual(state['checks'][0]['evidence_ids'],['E2','E3'])

    def test_waiting_and_clipboard_only_are_not_executed_gui_inspections(self):
        for actions in (['WAIT'],['time.sleep(3)'],['pyautogui.sleep(3)'],['pyperclip.copy("x")']):
            self.assertFalse(has_inspection_action(actions))
        self.assertTrue(has_inspection_action(['pyautogui.hotkey("ctrl", "o")']))


if __name__=='__main__':unittest.main()
