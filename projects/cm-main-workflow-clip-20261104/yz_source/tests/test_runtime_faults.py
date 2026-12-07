"""Fault injection through real bridge/transport accounting/pinned Solver; no GUI or network.

Model answers are scripted. These tests measure failure containment and scheduling,
not visual understanding, semantic correctness, or live-provider reliability.
"""
from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from python.runtime import MeteredClient
from python.suz_agent import SUZAgent
from test_five_roles import ScriptedRoles, screenshot
from test_runtime import configuration, response


BAD_JSON = '{"incomplete":'
DONE = '## Thought:\nInspect\n## Action:\nFinish\n```python\ncomputer.terminate(status="success")\n```'
ILLEGAL_ACTION = '## Thought:\nInspect\n## Action:\nInvalid\n```python\npyautogui.click(280, 140)\nos.system("NEVER_EXECUTE")\n```'


class FaultScript(ScriptedRoles):
    """Mutate actual scripted responses, without replacing any runtime component."""
    def __init__(self, faults=None, transform=None, **kwargs):
        super().__init__(**kwargs)
        self.faults = {key: list(values) for key, values in (faults or {}).items()}
        self.transform = transform

    def __call__(self, payload):
        result = super().__call__(payload)
        call = self.calls[-1]
        ctx = call['context'] or {}
        keys = [(call['role'], ctx.get('stage'), ctx.get('frame_id')), call['role']]
        for key in keys:
            if self.faults.get(key):
                fault = self.faults[key].pop(0)
                return fault(call, result) if callable(fault) else response(fault)
        return self.transform(call, result) if self.transform else result


class RuntimeFaultTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('urllib.request.urlopen', side_effect=AssertionError('network forbidden')))

    @contextmanager
    def harness(self, script, **overrides):
        cfg = configuration()
        cfg.update(monitor_every=99, route_window=99)
        cfg.update(overrides)
        with tempfile.TemporaryDirectory() as directory:
            meter = MeteredClient(cfg, directory, sender=script)
            agent = SUZAgent(cfg, directory, client=meter)
            try:
                yield agent, meter, Path(directory)
            finally:
                agent.close()

    def predict(self, agent, step=0, instruction='inspect desktop'):
        result = agent.predict(instruction, {'screenshot': screenshot(step)})
        if result[1] not in (['FAIL'], ['DONE']):
            agent.record_feedback('unknown', 'scripted public receipt')
        return result

    def assert_stopped_without_dispatch(self, agent, result, reason):
        self.assertEqual(result[1], ['FAIL'])
        self.assertIn(reason, result[2]['suz_status'])
        state = agent.bridge.call('snapshot')
        self.assertIsNone(state['pendingAction'])
        self.assertFalse(any(e['type'] == 'action_dispatched' for e in state['events']))
        self.assertIsNone(result[2]['official_success'])

    def test_invalid_converter_json_is_repaired_before_any_reasoning_call(self):
        script = FaultScript(faults={'converter': [BAD_JSON]})
        with self.harness(script) as (agent, meter, _):
            self.assertNotEqual(self.predict(agent)[1], ['FAIL'])
            self.assertEqual([c['role'] for c in script.calls], ['converter', 'converter', 'critic', 'planner', 'solver'])
            self.assertEqual(agent.bridge.call('snapshot')['semanticTrace']['current']['frame_id'], 'F0')
            self.assertTrue(all(c['status'] == 'settled' for c in meter.calls.values()))

    def test_initial_planner_bad_json_falls_back_then_recovers_on_original_cooldown(self):
        script = FaultScript(faults={'planner': [BAD_JSON,BAD_JSON]})
        with self.harness(script) as (agent, _, _):
            self.assertNotEqual(self.predict(agent, 0)[1], ['FAIL'])
            initial = agent.bridge.call('snapshot')
            self.assertIsNone(initial['planner']['active'])
            self.assertEqual(initial['planner']['routes'], [])
            self.assertEqual(initial['planner']['phase'], 'degraded')
            self.assertEqual([e['role'] for e in initial['roleErrors']], ['planner'])
            self.assertNotEqual(self.predict(agent, 1)[1], ['FAIL'])
            self.assertEqual(len(script.role_calls('planner')), 2)
            self.assertNotEqual(self.predict(agent, 2)[1], ['FAIL'])
            self.assertEqual([c['context']['frame_id'] for c in script.role_calls('planner')], ['F0','F0','F2'])
            self.assertEqual(agent.bridge.call('snapshot')['planner']['active'], 'D1')
            self.assertEqual(script.solver_count, 3)

    def test_monitor_bad_json_repairs_to_stall_and_still_forces_another_route(self):
        script = FaultScript(faults={('monitor', None, 'F2'): [BAD_JSON]}, stalled_frames={'F2'})
        with self.harness(script, monitor_every=1) as (agent, meter, _):
            for step in range(3):
                self.assertNotEqual(self.predict(agent, step)[1], ['FAIL'])
            self.assertEqual([c['context']['frame_id'] for c in script.role_calls('monitor')], ['F1', 'F2', 'F2'])
            self.assertEqual(agent.bridge.call('snapshot')['planner']['active'], 'D2')
            self.assertEqual(agent.bridge.call('snapshot')['planner']['switches'], 1)
            self.assertEqual(sum(c['role'] == 'monitor' for c in meter.calls.values()), 3)
            self.assertEqual([e for e in agent.bridge.call('snapshot')['roleErrors'] if e['role'] == 'monitor'], [])

    def test_exhausted_monitor_repair_keeps_solver_running_and_next_frame_recovers(self):
        script = FaultScript(faults={('monitor', None, 'F1'): [BAD_JSON, BAD_JSON]})
        with self.harness(script, monitor_every=1) as (agent, _, _):
            for step in (0, 1):
                self.assertNotEqual(self.predict(agent, step)[1], ['FAIL'])
            failed = agent.bridge.call('snapshot')
            self.assertEqual(failed['lastMonitor'], 1)
            self.assertEqual([e['role'] for e in failed['roleErrors']], ['monitor'])
            self.assertEqual(failed['planner']['active'], 'D1')
            self.assertFalse(agent.bridge.call('schedule')['monitor'])
            self.assertNotEqual(self.predict(agent, 2)[1], ['FAIL'])
            self.assertEqual(agent.bridge.call('snapshot')['lastMonitor'], 2)
            self.assertEqual(script.solver_count, 3)

    def test_critic_contract_json_repair_and_exhaustion_are_both_bounded(self):
        for failures in (1, 2):
            with self.subTest(failures=failures):
                script = FaultScript(faults={('critic', 'plan', 'F0'): [BAD_JSON] * failures})
                with self.harness(script) as (agent, meter, _):
                    result = self.predict(agent)
                    self.assertEqual(len(script.role_calls('critic')), 2)
                    if failures == 1:
                        self.assertNotEqual(result[1], ['FAIL'])
                        self.assertTrue(agent.bridge.call('snapshot')['contractReady'])
                        self.assertEqual(script.solver_count, 1)
                    else:
                        self.assert_stopped_without_dispatch(agent, result, 'public obligation planning failed')
                        self.assertEqual(script.solver_count, 0)
                        self.assertFalse(agent.bridge.call('snapshot')['contractReady'])
                        self.assertEqual(len(meter.calls), 3)

    def test_invalid_completion_audit_cannot_fall_through_to_review_or_acceptance(self):
        script = FaultScript(faults={('critic', 'audit', 'F0'): [BAD_JSON, BAD_JSON]}, done_after=1)
        with self.harness(script, semantic_completion_audit=True) as (agent, _, _):
            result = self.predict(agent)
            self.assertEqual(result[1], ['WAIT'])
            self.assertEqual(result[2]['suz_status'], 'needs_verification')
            self.assertEqual([c['context']['stage'] for c in script.role_calls('critic')], ['plan', 'audit', 'audit'])
            state = agent.bridge.call('snapshot')
            self.assertFalse(state.get('completionAudit', {}).get('decision') == 'supported')
            self.assertEqual(state['pendingAction']['action']['arguments']['command'], 'WAIT')
            self.assertEqual(state['pendingAction']['action']['points'], [])
            self.assertEqual(state['pendingAction']['frame'], 'F0')
            dispatched = [e for e in state['events'] if e['type'] == 'action_dispatched']
            self.assertEqual([e['callId'] for e in dispatched], [state['pendingAction']['callId']])
            self.assertEqual(state['transitions'], [])
            self.assertEqual(agent.actions, [])
            self.assertFalse(any(e['type'] == 'completion_requested' and e['allowed'] for e in state['events']))

    def test_review_bad_json_rejects_done_then_valid_later_review_can_finish(self):
        def always_done(call, result):
            return response(DONE) if call['role'] == 'solver' else result
        script = FaultScript(faults={('critic', 'review', 'F0'): [BAD_JSON, BAD_JSON]}, transform=always_done)
        with self.harness(script) as (agent, _, _):
            self.assertEqual(self.predict(agent, 0)[1], ['WAIT'])
            self.assertEqual(agent.actions, [])
            self.assertEqual(self.predict(agent, 1)[1], ['DONE'])
            state = agent.bridge.call('snapshot')
            self.assertTrue(state['review']['accepted'])
            self.assertEqual(state['review']['frame'], 'F1')
            self.assertEqual(len(agent.actions), 1)

    def test_repeated_rejected_done_records_only_waits_then_stops_at_limit(self):
        def reject_completion(call, result):
            if call['role'] == 'solver':
                return response(DONE)
            if call['role'] == 'critic' and call['context']['stage'] == 'review':
                ctx = call['context']
                return response(json.dumps({'decision': 'revise', 'assessments': [
                    {'id': o['id'], 'status': 'unknown', 'frame_ids': [ctx['frame_id']],
                     'basis': 'insufficient', 'reason': 'synthetic image cannot prove completion',
                     'next_step': 'inspect the requested result'} for o in ctx['obligations']]}))
            return result
        script = FaultScript(transform=reject_completion)
        with self.harness(script, max_rejected_done=3) as (agent, meter, _):
            self.assertEqual(self.predict(agent, 0)[1], ['WAIT'])
            self.assertEqual(self.predict(agent, 1)[1], ['WAIT'])
            result = self.predict(agent, 2)
            self.assertEqual(result[1], ['FAIL'])
            self.assertIn('repeated unsupported completion', result[2]['suz_status'])
            self.assertIsNone(result[2]['official_success'])
            state = agent.bridge.call('snapshot')
            self.assertIsNone(state['pendingAction'])
            dispatched = [e for e in state['events'] if e['type'] == 'action_dispatched']
            self.assertEqual([e['callId'] for e in dispatched], ['A0', 'A1'])
            self.assertEqual([t['action']['arguments']['command'] for t in state['transitions']], ['WAIT', 'WAIT'])
            self.assertEqual([(t['before'], t['after']) for t in state['transitions']], [('F0', 'F1'), ('F1', 'F2')])
            requested = [e for e in state['events'] if e['type'] == 'completion_requested']
            self.assertEqual(len(requested), 3)
            self.assertTrue(all(not e['allowed'] for e in requested))
            count = len(meter.calls)
            self.assertEqual(self.predict(agent, 3)[1], ['FAIL'])
            self.assertEqual(len(meter.calls), count)
            self.assertEqual(agent.actions, [])
            self.assertEqual(agent.rejected_done, 3)

    def test_request_limit_during_converter_repair_stops_without_unmetered_fallback(self):
        script = FaultScript(faults={'converter': [BAD_JSON]})
        with self.harness(script, max_requests=1) as (agent, meter, _):
            result = self.predict(agent)
            self.assert_stopped_without_dispatch(agent, result, 'request limit reached')
            self.assertEqual([c['role'] for c in script.calls], ['converter'])
            self.assertEqual(len(meter.calls), 1)
            self.assertEqual(meter.calls[1]['status'], 'settled')

    def test_budget_exhaustion_between_roles_stops_before_next_request(self):
        script = FaultScript()
        # One maximum reservation is .0024 CNY; settled usage is .00028 CNY.
        with self.harness(script, budget_cny=.0025, max_input_tokens=1000,
                          max_output_tokens=100, role_max_tokens=100) as (agent, meter, _):
            result = self.predict(agent)
            self.assert_stopped_without_dispatch(agent, result, 'budget cannot reserve')
            self.assertEqual([c['role'] for c in script.calls], ['converter'])
            self.assertAlmostEqual(meter.spent, .00028)

    def test_wall_clock_exhaustion_between_roles_preserves_paid_call_and_stops(self):
        clock = [0.0]
        def expire_after_conversion(call, result):
            if call['role'] == 'converter':
                clock[0] = 2.0
            return result
        script = FaultScript(transform=expire_after_conversion)
        with patch('python.runtime.time.monotonic', side_effect=lambda: clock[0]):
            with self.harness(script, max_seconds=1) as (agent, meter, _):
                result = self.predict(agent)
                self.assert_stopped_without_dispatch(agent, result, 'wall-time limit reached')
                self.assertEqual([c['role'] for c in script.calls], ['converter'])
                self.assertEqual(meter.calls[1]['status'], 'settled')

    def test_incomplete_usage_retains_reservation_and_prevents_further_roles(self):
        def omit_completion_usage(call, result):
            return {**result, 'usage': {'prompt_tokens': 100}}
        script = FaultScript(faults={'converter': [omit_completion_usage]})
        with self.harness(script) as (agent, meter, _):
            result = self.predict(agent)
            self.assert_stopped_without_dispatch(agent, result, 'missing complete token usage')
            self.assertEqual(meter.calls[1]['status'], 'reserved')
            self.assertEqual(meter.spent, meter.calls[1]['reserved_cny'])
            self.assertEqual(len(script.calls), 1)

    def test_incomplete_output_stops_after_paid_call_without_executing_partial_content(self):
        cases = [
            ('truncated', lambda call, result: response(choices=[{'finish_reason': 'length', 'message': {'content': '{}'}}]), 'no recovery allowance'),
            ('missing_choice', lambda call, result: response(choices=[]), 'incomplete model output'),
            ('empty', lambda call, result: response(''), 'empty model output'),
        ]
        for label, fault, reason in cases:
            with self.subTest(case=label):
                script = FaultScript(faults={'converter': [fault]})
                with self.harness(script, bounded_response_recovery=False) as (agent, meter, _):
                    result = self.predict(agent)
                    self.assert_stopped_without_dispatch(agent, result, reason)
                    self.assertEqual(len(meter.calls), 1)
                    self.assertEqual(meter.calls[1]['status'], 'settled')

    def test_empty_converter_output_transport_recovery_remains_metered_and_then_usable(self):
        script = FaultScript(faults={'converter': ['']})
        with self.harness(script, bounded_response_recovery=True) as (agent, meter, _):
            self.assertNotEqual(self.predict(agent)[1], ['FAIL'])
            self.assertEqual([c['role'] for c in script.calls][:2], ['converter', 'converter'])
            self.assertEqual(sum(c['role'] == 'converter' for c in meter.calls.values()), 2)
            self.assertEqual(agent.bridge.call('snapshot')['semanticTrace']['current']['frame_id'], 'F0')

    def test_illegal_solver_action_never_reaches_pending_execution(self):
        script = FaultScript(faults={'solver': [ILLEGAL_ACTION, ILLEGAL_ACTION]})
        with self.harness(script, external_vlm_adapter=True) as (agent, meter, _):
            result = self.predict(agent)
            self.assert_stopped_without_dispatch(agent, result, 'unsupported GUI action after bounded repair')
            self.assertEqual(sum(c['role'] == 'solver' for c in meter.calls.values()), 2)
            self.assertEqual(agent.actions, [])

    def test_solver_action_repair_dispatches_only_repaired_gui_action(self):
        script = FaultScript(faults={'solver': [ILLEGAL_ACTION]})
        with self.harness(script, external_vlm_adapter=True) as (agent, meter, _):
            result = self.predict(agent)
            self.assertEqual(result[1], ['pyautogui.click(280, 140)'])
            state = agent.bridge.call('snapshot')
            self.assertEqual(sum(e['type'] == 'action_dispatched' for e in state['events']), 1)
            self.assertNotIn('NEVER_EXECUTE', json.dumps(state['pendingAction']))
            self.assertEqual(sum(c['role'] == 'solver' for c in meter.calls.values()), 2)

    def test_exited_controller_returns_fail_and_does_not_retry_models(self):
        script = FaultScript()
        with self.harness(script) as (agent, meter, directory):
            self.assertNotEqual(self.predict(agent)[1], ['FAIL'])
            count = len(meter.calls)
            agent.bridge.process.terminate()
            agent.bridge.process.wait(timeout=5)
            result = self.predict(agent, 1)
            self.assertEqual(result[1], ['FAIL'])
            self.assertIn('controller', result[2]['suz_status'])
            self.assertEqual(len(meter.calls), count)
            events = [json.loads(line) for line in (directory / 'agent.jsonl').read_text(encoding='utf-8').splitlines()]
            self.assertTrue(any(e['event'] == 'controller_halt_unavailable' for e in events))
            try:
                agent.close()
                self.assertTrue(agent.bridge.process.stdin.closed, 'exited controller stdin must also be closed')
            finally:
                # Keep a failed regression from leaking the pipe in the test process.
                if not agent.bridge.process.stdin.closed:
                    agent.bridge.process.stdin.close()

    def test_halted_controller_returns_fail_without_more_model_calls(self):
        script = FaultScript()
        with self.harness(script) as (agent, meter, _):
            self.assertNotEqual(self.predict(agent)[1], ['FAIL'])
            count = len(meter.calls)
            agent.bridge.call('halt', reason='external test stop')
            result = self.predict(agent, 1)
            self.assertEqual(result[1], ['FAIL'])
            self.assertEqual(len(meter.calls), count)

    def test_changed_instruction_stops_before_recording_a_cross_task_frame(self):
        script = FaultScript()
        with self.harness(script) as (agent, meter, _):
            self.assertNotEqual(self.predict(agent)[1], ['FAIL'])
            count = len(meter.calls)
            result = self.predict(agent, 1, instruction='different task')
            self.assertEqual(result[1], ['FAIL'])
            self.assertIn('task changed within run', result[2]['suz_status'])
            self.assertEqual(len(meter.calls), count)
            state = agent.bridge.call('snapshot')
            self.assertEqual(state['instruction'], 'inspect desktop')
            self.assertEqual(state['current'], 'F0')
            self.assertEqual(len(state['frames']), 1)


if __name__ == '__main__':
    unittest.main()
