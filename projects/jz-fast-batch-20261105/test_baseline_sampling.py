"""Sampling boundary unit tests with archived outputs; zero API/GUI.

The production request comparator is used. Native host/input preparation are
isolated test doubles so these synthetic fixtures cannot become live evidence.
"""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

EXP = Path(__file__).resolve().parent
sys.path.insert(0, str(EXP.parent / 'JZ' / 'tests'))
from test_evaluation_runner import runner  # Native request schema and Windows accounting guard.
from python import main_workflow_evaluation as native
from python import main_workflow_execution as execution
from baseline_sampling import sample_baseline


class BaselineSamplingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=EXP)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root / 'sample'
        self.request = {'schema_version': 1, 'case': {'case_id': 'case', 'task_id': 'heldout',
            'kind': 'normal', 'role': 'main_workflow', 'intervention_scope': 'main_workflow',
            'fixture_dir': str(self.root / 'source'),
            'expect': {'checks': [{'path': 'state.mainWorkflowExecution.status', 'equals': 'waiting_observation'}]}},
            'task_level': False, 'arm': 'baseline', 'allow_live': True, 'budget_cny': 1,
            'version': {'id': 'baseline', 'policy_id': 'policy', 'experiences': [], 'workflow': {'hook': 'agent_main'}},
            'runtime_sha256': 'runtime', 'output_dir': str(self.output), 'base_dir': str(self.root), 'node': 'node'}
        self.prefix = [{'role': 'monitor', 'payload': {'messages': [{'role': 'user', 'content': 'Frozen input'}]},
                        'output': json.dumps({'latest_action': {'evidence_id': 'E2', 'outcome': 'effective'}})}]
        self.calls = copy.deepcopy(self.prefix)
        self.before = {'taskId': 'heldout', 'current': 'F2', 'step': 2, 'recent': ['E1', 'E2'],
                       'feedback': [{'role': 'monitor', 'step': 1}], 'halted': None}
        self.after = {**copy.deepcopy(self.before), 'pendingAction': {'actions': ['WAIT']},
                      'mainWorkflowExecution': {'status': 'waiting_observation'}}
        self.after['feedback'].append(self.monitor('effective'))
        self.state = copy.deepcopy(self.before)
        self.closed = False
        self.agent = None
        self.output_texts = []
        self.audit_events = []

    @staticmethod
    def monitor(outcome, evidence='E2', step=2):
        return {'role': 'monitor', 'step': step, 'latest_action': {'evidence_id': evidence, 'outcome': outcome}}

    def make_agent(self, prepared, request, output, client):
        self.agent = types.SimpleNamespace(instruction='Frozen task', client=client,
            bridge=types.SimpleNamespace(call=lambda op: copy.deepcopy(self.state), close=self.close))
        return self.agent

    def close(self):
        self.closed = True

    def execute(self, agent, instruction, screenshot):
        for row in self.calls:
            self.output_texts.append(agent.client.complete(row['role'], row['payload']))
        self.state = copy.deepcopy(self.after)
        if self.audit_events:
            (self.output / 'agent.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in self.audit_events))
        return 'proposal', ['WAIT'], {}

    def protocol_events(self, role='monitor', repaired=True):
        operation = {'run_id': 'run', 'frame_id': 'F2', 'token': 'token',
                     'type': 'solver' if role == 'solver' else 'role'}
        if role != 'solver':
            operation.update(role=role, stage=None)
        self.audit_events = [{'event': 'main_workflow_host_operation', **operation},
            {'event': 'solver_protocol_rejected' if role == 'solver' else 'role_protocol_rejected',
             'reason': 'Native parser rejected the archived answer', 'attempt': 0,
             **({} if role == 'solver' else {'role': role})}]
        if role == 'solver' and repaired:
            self.audit_events.append({'event': 'solver_protocol_validated', 'actions': ['WAIT']})
        self.audit_events.append({'event': 'main_workflow_host_result', **operation,
                                 'outcome': ('action' if role == 'solver' else 'success') if repaired else 'failure'})

    def sample(self):
        prepared = {'prefix': self.prefix, 'screenshot': b'frozen'}
        with patch.object(native, 'prepare_main_input', return_value=prepared), \
                patch.object(native, 'make_agent', side_effect=self.make_agent), \
                patch.object(execution, 'execute_main_workflow', side_effect=self.execute):
            return sample_baseline(self.request, self.output)

    def test_kind_and_index_come_from_accepted_feedback_not_raw_output(self):
        self.after['feedback'].insert(1, {'role': 'critic', 'verdict': 'protocol'})
        self.after['feedback'][-1] = self.monitor('ineffective')
        value = self.sample()
        self.assertTrue(value['eligible'])
        self.assertEqual(value['kind'], 'failure')
        self.assertEqual(value['expect']['checks'][0], {'path': 'state.feedback.2.latest_action.outcome', 'equals': 'ineffective'})
        self.assertEqual(self.output_texts, [self.prefix[0]['output']])
        self.assertEqual((value['model_calls'], value['gui_actions']), (0, 0))
        self.assertTrue(self.closed)
        self.assertEqual(json.loads((self.output / 'baseline-final-controller.json').read_bytes()), self.after)

    def test_rejected_raw_monitor_is_ineligible_even_when_host_reaches_boundary(self):
        self.after['feedback'] = copy.deepcopy(self.before['feedback'])
        value = self.sample()
        self.assertFalse(value['eligible'])
        self.assertIsNone(value['kind'])
        self.assertEqual(value['accepted_feedback'], [])

    def test_accepted_normal_monitor_generates_normal_control(self):
        value = self.sample()
        self.assertEqual(value['kind'], 'normal')
        self.assertEqual(value['expect']['checks'][1]['equals'], 'E2')
        self.assertEqual(value['replayed_calls'], len(self.prefix))

    def test_accepted_uncertain_or_wrong_transition_is_not_forced_into_failure(self):
        self.after['feedback'] += [self.monitor('ineffective', evidence='E1')]
        self.after['feedback'][1] = self.monitor('uncertain')
        self.assertFalse(self.sample()['eligible'])

    def test_same_transition_from_prior_step_is_ineligible(self):
        self.after['feedback'][1] = self.monitor('effective', step=1)
        self.assertFalse(self.sample()['eligible'])

    def test_changed_request_stops_before_archived_response(self):
        self.calls[0]['payload']['messages'][0]['content'] = 'Different input'
        with self.assertRaisesRegex(ValueError, 'differs from archived'):
            self.sample()
        self.assertEqual(self.output_texts, [])
        self.assertTrue(self.closed)
        self.assertTrue((self.output / 'baseline-sampling-rejection.json').exists())

    def test_changed_role_cannot_receive_old_role_response(self):
        self.calls[0]['role'] = 'planner'
        with self.assertRaisesRegex(ValueError, 'differs from archived'):
            self.sample()

    def test_new_request_without_archived_response_is_rejected(self):
        self.calls.append(copy.deepcopy(self.calls[0]))
        with self.assertRaisesRegex(ValueError, 'unarchived'):
            self.sample()

    def test_unconsumed_archived_prefix_is_rejected(self):
        self.prefix.append(copy.deepcopy(self.prefix[0]))
        with self.assertRaisesRegex(ValueError, 'complete archived prefix'):
            self.sample()

    def test_terminal_instead_of_observation_boundary_is_rejected(self):
        self.after['mainWorkflowExecution']['status'] = 'terminal'
        with self.assertRaisesRegex(ValueError, 'observation boundary'):
            self.sample()

    def test_new_frame_is_rejected(self):
        self.after['current'] = 'F3'
        with self.assertRaisesRegex(ValueError, 'crossed the frozen'):
            self.sample()

    def test_prior_feedback_mutation_is_rejected(self):
        self.after['feedback'][0]['step'] = 200
        with self.assertRaisesRegex(ValueError, 'changed prior feedback'):
            self.sample()

    def test_synthetic_origin_mode_never_reaches_native_preparation(self):
        self.request['allow_live'] = False
        with patch.object(native, 'prepare_main_input') as prepare:
            with self.assertRaisesRegex(ValueError, 'strict live-origin'):
                sample_baseline(self.request, self.output)
            prepare.assert_not_called()

    def test_candidate_arm_is_refused(self):
        self.request['arm'] = 'candidate'
        with self.assertRaisesRegex(ValueError, 'baseline main'):
            self.sample()

    def test_sampling_does_not_overwrite_existing_artifacts(self):
        self.output.mkdir()
        (self.output / 'saved').write_text('prior evidence')
        with self.assertRaisesRegex(ValueError, 'fresh or empty'):
            self.sample()
        self.assertEqual((self.output / 'saved').read_text(), 'prior evidence')

    def test_native_host_abort_becomes_an_ordinary_sample_rejection(self):
        from python.runtime import RunStop
        def abort(*args):
            raise RunStop('native gate rejected replay')
        self.execute = abort
        with self.assertRaisesRegex(ValueError, 'native gate rejected'):
            self.sample()
        self.assertTrue(self.closed)

    def test_repaired_role_protocol_is_failure_without_requiring_error_in_candidate_expectation(self):
        self.protocol_events()
        value = self.sample()
        self.assertEqual(value['kind'], 'failure')
        self.assertEqual(value['failure_reason'], 'repaired_protocol_rejection')
        self.assertEqual(value['expect']['checks'][0]['equals'], 'effective')
        self.assertEqual(len(value['expect']['checks']), 3)
        rejection = value['protocol_rejections'][0]
        self.assertTrue(rejection['repaired'])
        self.assertEqual(rejection['line'], 2)
        self.assertEqual(rejection['event'], self.audit_events[1])
        self.assertEqual(rejection['repair_confirmation']['line'], 3)
        raw = (self.output / 'agent.jsonl').read_bytes()
        self.assertEqual(value['protocol_audit']['sha256'], hashlib.sha256(raw).hexdigest())
        self.assertEqual(json.loads((self.output / 'baseline-protocol-audit.json').read_bytes())['protocol_rejections'], value['protocol_rejections'])

    def test_repaired_solver_requires_native_validation_and_matching_success(self):
        self.protocol_events(role='solver')
        value = self.sample()
        self.assertEqual(value['kind'], 'failure')
        self.assertEqual(value['protocol_rejections'][0]['repair_confirmation']['solver_validation']['line'], 3)

    def test_unrepaired_role_rejection_is_recorded_without_claiming_repair(self):
        self.protocol_events(repaired=False)
        value = self.sample()
        self.assertEqual(value['kind'], 'normal')
        self.assertIsNone(value['failure_reason'])
        self.assertFalse(value['protocol_rejections'][0]['repaired'])

    def test_solver_host_success_without_protocol_validation_is_insufficient(self):
        self.protocol_events(role='solver')
        self.audit_events = [row for row in self.audit_events if row['event'] != 'solver_protocol_validated']
        value = self.sample()
        self.assertEqual(value['kind'], 'normal')
        self.assertFalse(value['protocol_rejections'][0]['repaired'])

    def test_other_operation_token_cannot_confirm_a_repair(self):
        self.protocol_events()
        self.audit_events[-1]['token'] = 'different'
        self.assertEqual(self.sample()['kind'], 'normal')

    def test_another_frame_cannot_supply_a_protocol_failure(self):
        self.protocol_events()
        self.audit_events[0]['frame_id'] = self.audit_events[-1]['frame_id'] = 'F1'
        self.assertEqual(self.sample()['kind'], 'normal')

    def test_transport_budget_or_model_text_are_not_protocol_failure_events(self):
        self.audit_events = [{'event': 'transport_failed', 'reason': 'role_protocol_rejected'},
                             {'event': 'budget_exhausted', 'reason': 'solver_protocol_rejected'},
                             {'event': 'role_output', 'output': '{"event":"role_protocol_rejected"}'}]
        value = self.sample()
        self.assertEqual(value['kind'], 'normal')
        self.assertEqual(value['protocol_rejections'], [])

    def test_protocol_repair_still_requires_accepted_monitor_evidence(self):
        self.protocol_events()
        self.after['feedback'] = copy.deepcopy(self.before['feedback'])
        value = self.sample()
        self.assertFalse(value['eligible'])
        self.assertTrue(value['protocol_rejections'][0]['repaired'])

    def test_pending_monitor_can_validate_a_real_protocol_failure_scenario(self):
        self.protocol_events(role='solver')
        self.after['feedback'][1] = self.monitor('pending')
        value = self.sample()
        self.assertTrue(value['eligible'])
        self.assertEqual(value['kind'], 'failure')
        self.assertEqual(value['expect']['checks'][0]['equals'], 'pending')


if __name__ == '__main__':
    unittest.main()
