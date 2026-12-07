"""Offline scheduling and protocol checks against the actual Node bridge and pinned Solver.

The screenshots and model outputs are scripted fixtures, not capability measurements.
"""
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from python.runtime import MeteredClient
from python.suz_agent import SUZAgent
from test_runtime import configuration, response


def screenshot(step=0):
    output = io.BytesIO()
    Image.new('RGB', (560, 560), (220 - step * 20, 235, 245)).save(output, format='PNG')
    return output.getvalue()


class ScriptedRoles:
    """Return valid role protocols; selectively corrupt Converter output for repairs."""
    def __init__(self, converter_failures=None, stalled_frames=(), done_after=None):
        self.calls = []
        self.converter_failures = dict(converter_failures or {})
        self.stalled_frames = set(stalled_frames)
        self.done_after = done_after
        self.solver_count = 0
        self.planner_count = 0

    def __call__(self, payload):
        system = payload['messages'][0]['content']
        if 'GUI semantic converter' in system:
            role = 'converter'
        elif 'Independently compare the ORIGINAL' in system:
            role = 'critic'
        elif 'stage=plan' in system:
            role = 'critic'
        elif 'semantic direction planner' in system:
            role = 'planner'
        elif 'BEFORE and AFTER' in system:
            role = 'monitor'
        else:
            role = 'solver'
        # The original user message stays at index 1 during bounded protocol repair.
        ctx = json.loads(payload['messages'][1]['content'][0]['text']) if role != 'solver' else None
        self.calls.append({'role': role, 'context': copy.deepcopy(ctx), 'payload': copy.deepcopy(payload)})
        if role == 'converter':
            frame = ctx['frame_id']
            if self.converter_failures.get(frame, 0):
                self.converter_failures[frame] -= 1
                return response('{}')
            ids = list(ctx['evidence'])
            value = {
                'current_state': {'frame_id': frame, 'app': 'unknown', 'surface': 'synthetic fixture',
                                  'visible_facts': ['A solid-color fixture is visible.'],
                                  'unknowns': ['No actual application state is shown.']},
                'transitions': [
                    {'evidence_id': eid, 'before_frame_id': row['frame_ids'][0],
                     'after_frame_id': row['frame_ids'][1], 'operation': 'scripted GUI click',
                     'observed_changes': [], 'unchanged': ['Solid-color fixture remains.'],
                     'unknowns': ['Effect on application state is unknown.']}
                    for eid, row in ctx['evidence'].items()],
                'segments': [{'summary': 'Scripted clicks with unknown application effects.',
                              'evidence_ids': ids}] if ids else [],
            }
        elif role == 'critic':
            if ctx['stage'] == 'plan':
                value = {'obligations': [{'id': 'G1', 'quote': 'desktop', 'predicate': 'inspect desktop'}]}
            elif ctx['stage'] == 'audit':
                value = {'decision': 'supported', 'target': 'desktop', 'requested_effect': 'inspect desktop',
                         'observed_effect': 'scripted inspection', 'equivalent': True, 'unverified': [],
                         'frame_ids': [ctx['frame_id']], 'reason': 'scripted acceptance fixture'}
            else:
                value = {'decision': 'accept', 'assessments': [
                    {'id': o['id'], 'status': 'met', 'frame_ids': [ctx['frame_id']],
                     'basis': 'visible_result', 'reason': 'scripted acceptance fixture'}
                    for o in ctx['obligations']]}
        elif role == 'monitor':
            ids = list(ctx['evidence'])
            stalled = ctx['frame_id'] in self.stalled_frames
            value = {'verdict': 'stalled' if stalled else 'uncertain',
                     'reason': 'scripted progress judgment', 'evidence_ids': ids[-2:] if stalled else ids[-1:],
                     'memories': []}
        elif role == 'planner':
            self.planner_count += 1
            ids = list(ctx['evidence'])[-2:]
            mechanism = 'inspect distinct fixture control ' + str(self.planner_count)
            value = {
                'task_model': {'problem': 'inspect desktop', 'environment': 'unknown', 'unknowns': ['fixture only']},
                'new_routes': [{'id': 'N1', 'hypothesis': mechanism, 'mechanism': mechanism,
                                'target': 'desktop', 'steps': ['inspect visible control', 'verify visible result'],
                                'progress_signal': 'relevant visible change', 'abandon_when': 'no relevant change',
                                'evidence_ids': ids}],
                'evaluations': [
                    {'route_id': r['id'], 'suitability': .1, 'disposition': 'retain',
                     'reason': 'scripted previous route', 'evidence_ids': ids}
                    for r in ctx['retained_routes']]
                    + [{'route_id': 'N1', 'suitability': .9, 'disposition': 'retain',
                        'reason': 'scripted alternative route', 'evidence_ids': ids}],
                'reason': 'scripted direction selection', 'evidence_ids': ids,
                'contrast': {'dimension': 'mechanism', 'reason': 'inspect a different fixture control'},
            }
            if ctx['diagnosis_required']:
                value['diagnosis'] = {'alternatives': [
                    {'hypothesis': 'previous control may be inactive', 'check': 'inspect another control',
                     'difference': 'change attempted target', 'evidence_ids': ids}]}
        else:
            self.solver_count += 1
            action = 'computer.terminate(status="success")' if self.solver_count == self.done_after else 'pyautogui.click(x=280, y=140)'
            return response('## Observation\nSynthetic screen\n## Thought\nFollow route\n'
                            '## Action\nInspect desktop\n```python\n' + action + '\n```')
        return response(json.dumps(value))

    def role_calls(self, role):
        return [call for call in self.calls if call['role'] == role]


class FiveRoleTests(unittest.TestCase):
    def make_agent(self, directory, script, **overrides):
        cfg = configuration()
        cfg.update(monitor_every=99, route_window=99)
        cfg.update(overrides)
        meter = MeteredClient(cfg, directory, sender=script)
        agent = SUZAgent(cfg, directory, client=meter)
        self.addCleanup(agent.close)
        return agent, meter

    def predict(self, agent, step):
        with patch('urllib.request.urlopen', side_effect=AssertionError('offline test cannot use network')):
            result = agent.predict('inspect desktop', {'screenshot': screenshot(step), 'accessibility_tree': 'HIDDEN_FIXTURE'})
        agent.record_feedback('unknown', 'synthetic public receipt')
        self.assertNotEqual(result[1], ['FAIL'], result)
        return result

    def test_initial_conversion_precedes_reasoning_and_is_metered(self):
        with tempfile.TemporaryDirectory() as directory:
            script = ScriptedRoles()
            agent, meter = self.make_agent(directory, script)
            self.predict(agent, 0)
            self.assertEqual([c['role'] for c in script.calls], ['converter', 'critic', 'planner', 'solver'])
            self.assertEqual([c['role'] for c in meter.calls.values()], ['converter', 'critic', 'planner', 'solver'])
            self.assertTrue(all(c['status'] == 'settled' for c in meter.calls.values()))
            self.assertAlmostEqual(meter.spent, 4 * .00028)
            self.assertFalse(agent.bridge.call('schedule')['converter'])
            self.assertNotIn('HIDDEN_FIXTURE', json.dumps(script.calls))
            self.assertEqual(agent.bridge.call('snapshot')['semanticTrace']['current']['frame_id'], 'F0')
            agent.close()

    def test_periodic_planner_adds_one_converter_without_converting_ordinary_steps(self):
        with tempfile.TemporaryDirectory() as directory:
            script = ScriptedRoles()
            agent, _ = self.make_agent(directory, script, route_window=2)
            for step in range(5):
                self.predict(agent, step)
            self.assertEqual([c['context']['frame_id'] for c in script.role_calls('converter')], ['F0', 'F2', 'F4'])
            plans = script.role_calls('planner')
            self.assertEqual([c['context']['frame_id'] for c in plans], ['F0', 'F2', 'F4'])
            self.assertTrue(all(not c['context']['diagnosis_required'] for c in plans))
            self.assertEqual(script.role_calls('monitor'), [])
            self.assertFalse((Path(directory) / 'derived-views').exists())
            agent.close()

    def test_monitor_triggered_replan_reuses_conversion_and_merges_diagnosis(self):
        with tempfile.TemporaryDirectory() as directory:
            script = ScriptedRoles(stalled_frames={'F2'})
            agent, _ = self.make_agent(directory, script, monitor_every=1)
            for step in range(3):
                self.predict(agent, step)
            self.assertEqual([c['context']['frame_id'] for c in script.role_calls('converter')], ['F0', 'F1', 'F2'])
            plans = script.role_calls('planner')
            self.assertEqual([c['context']['diagnosis_required'] for c in plans], [False, True])
            final_frame = [c['role'] for c in script.calls if c['context'] and c['context']['frame_id'] == 'F2']
            self.assertEqual(final_frame, ['converter', 'monitor', 'planner'])
            self.assertNotIn('advisor', [c['role'] for c in script.calls])
            snapshot = agent.bridge.call('snapshot')
            self.assertEqual(snapshot['planner']['active'], 'D2')
            self.assertEqual(snapshot['planner']['switches'], 1)
            self.assertEqual(snapshot['diagnosis']['frame_id'], 'F2')
            derived = Path(directory) / 'derived-views'
            self.assertEqual(len(list(derived.glob('planner-F2-*.png'))), 2)
            self.assertEqual(list(derived.glob('advisor-*.png')), [])
            self.assertFalse(agent.bridge.call('schedule')['converter'])
            agent.close()

    def test_converter_repairs_once_and_both_requests_are_charged(self):
        with tempfile.TemporaryDirectory() as directory:
            script = ScriptedRoles(converter_failures={'F0': 1})
            agent, meter = self.make_agent(directory, script)
            self.predict(agent, 0)
            converter = script.role_calls('converter')
            self.assertEqual(len(converter), 2)
            repair = converter[1]['payload']['messages'][-1]['content']
            self.assertIn('CURRENT screenshot is F0', repair)
            self.assertIn('current_state, transitions and segments', repair)
            self.assertIn('Do not output routes', repair)
            self.assertEqual([c['role'] for c in meter.calls.values()].count('converter'), 2)
            self.assertAlmostEqual(meter.spent, 5 * .00028)
            snapshot = agent.bridge.call('snapshot')
            self.assertEqual(snapshot['semanticTrace']['current']['frame_id'], 'F0')
            self.assertEqual(snapshot['roleErrors'], [])
            self.assertFalse(agent.bridge.call('schedule')['converter'])
            agent.close()

    def test_adaptive_monitor_trigger_flushes_latest_text_before_planner(self):
        with tempfile.TemporaryDirectory() as directory:
            script = ScriptedRoles(stalled_frames={'F2'})
            agent, _ = self.make_agent(directory, script, monitor_every=3, adaptive_recovery=True)
            for step in range(3):
                self.predict(agent, step)
            calls = [c for c in script.calls if c['context'] and c['context']['frame_id']=='F2']
            self.assertEqual([c['role'] for c in calls], ['monitor','converter','planner'])
            plan = calls[-1]['context']
            self.assertTrue(plan['semantic_readiness']['complete'])
            self.assertEqual(plan['semantic_readiness']['missing_trigger_evidence_ids'], [])
            self.assertEqual(plan['semantic_trace']['pending_count'], 0)
            self.assertEqual(plan['semantic_trace']['current']['frame_id'], 'F2')
            agent.close()

    def test_new_trigger_conversion_failure_keeps_raw_fallback_without_repeat_loop(self):
        with tempfile.TemporaryDirectory() as directory:
            script = ScriptedRoles(stalled_frames={'F2'}, converter_failures={'F2':2})
            agent, _ = self.make_agent(directory, script, monitor_every=3, adaptive_recovery=True)
            for step in range(3):
                self.predict(agent, step)
            calls = [c for c in script.calls if c['context'] and c['context']['frame_id']=='F2']
            self.assertEqual([c['role'] for c in calls], ['monitor','converter','converter','planner'])
            plan = calls[-1]
            self.assertFalse(plan['context']['semantic_readiness']['complete'])
            self.assertEqual(plan['context']['semantic_readiness']['missing_trigger_evidence_ids'], ['E1','E2'])
            self.assertTrue(any(x['type']=='image_url' for x in plan['payload']['messages'][1]['content']))
            agent._refresh_planner_semantics()
            self.assertEqual(len(script.role_calls('converter')),3)
            agent.close()

    def test_planner_entry_catches_up_failed_conversion_backlog_in_order(self):
        with tempfile.TemporaryDirectory() as directory:
            script = ScriptedRoles(converter_failures={'F4':2,'F5':2})
            agent, _ = self.make_agent(directory, script, adaptive_recovery=True)
            for step in range(7):
                self.predict(agent, step)
            self.assertEqual(agent.bridge.call('snapshot')['semanticTrace']['lastEvidenceNumber'],4)
            # This is also the entry used by control-recovery Planner calls.
            agent._role('planner')
            state = agent.bridge.call('snapshot')
            self.assertEqual(state['semanticTrace']['lastEvidenceNumber'],6)
            self.assertEqual([r['evidence_id'] for r in state['semanticTrace']['records']],
                             ['E1','E2','E3','E4','E5','E6'])
            self.assertTrue(script.role_calls('planner')[-1]['context']['semantic_readiness']['complete'])
            self.assertEqual([c['context']['frame_id'] for c in script.role_calls('converter')].count('F6'),2)
            agent.close()

    def test_converter_failure_uses_raw_fallback_and_does_not_retry_same_frame(self):
        with tempfile.TemporaryDirectory() as directory:
            script = ScriptedRoles(converter_failures={'F0': 2})
            agent, _ = self.make_agent(directory, script, monitor_every=1)
            self.predict(agent, 0)
            snapshot = agent.bridge.call('snapshot')
            self.assertEqual([e['role'] for e in snapshot['roleErrors']], ['converter'])
            self.assertEqual(snapshot['lastConverterAttemptFrame'], 'F0')
            self.assertFalse(agent.bridge.call('schedule')['converter'])
            plan_content = script.role_calls('planner')[0]['payload']['messages'][1]['content']
            self.assertTrue(any(c['type'] == 'image_url' for c in plan_content))
            self.assertEqual(script.solver_count, 1)
            self.predict(agent, 1)
            self.assertEqual([c['context']['frame_id'] for c in script.role_calls('converter')], ['F0', 'F0', 'F1'])
            self.assertEqual(agent.bridge.call('snapshot')['semanticTrace']['current']['frame_id'], 'F1')
            self.assertEqual(script.solver_count, 2)
            agent.close()

    def test_completion_audit_and_review_keep_raw_images_without_extra_conversion(self):
        with tempfile.TemporaryDirectory() as directory:
            script = ScriptedRoles(done_after=2)
            agent, _ = self.make_agent(directory, script, semantic_completion_audit=True)
            self.predict(agent, 0)
            result = self.predict(agent, 1)
            self.assertEqual(result[1], ['DONE'])
            self.assertEqual([c['context']['frame_id'] for c in script.role_calls('converter')], ['F0'])
            critics = script.role_calls('critic')
            self.assertEqual([c['context']['stage'] for c in critics], ['plan', 'audit', 'review'])
            for call in critics:
                self.assertNotIn('semantic_trace', call['context'])
                content = call['payload']['messages'][1]['content']
                self.assertTrue(any(c['type'] == 'image_url' for c in content))
            self.assertNotIn('planner', critics[1]['context'])
            self.assertEqual(critics[1]['context']['frame_id'], 'F1')
            agent.close()

    def test_baseline_remains_only_solver_even_when_every_schedule_would_fire(self):
        with tempfile.TemporaryDirectory() as directory:
            script = ScriptedRoles(done_after=4)
            agent, meter = self.make_agent(directory, script, mode='opencua_baseline', monitor_every=1, route_window=1)
            for step in range(4):
                result = self.predict(agent, step)
            self.assertEqual(result[1], ['DONE'])
            self.assertEqual([c['role'] for c in meter.calls.values()], ['solver'] * 4)
            self.assertEqual([c['role'] for c in script.calls], ['solver'] * 4)
            self.assertEqual(agent.bridge.call('snapshot')['semanticTrace']['records'], [])
            self.assertIsNone(agent.guidance)
            agent.close()


if __name__ == '__main__':
    unittest.main()
