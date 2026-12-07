"""Bounded workflow host checks. All role clients are synthetic; no GUI/network."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'yz_source'))
if os.name == 'nt' and 'fcntl' not in sys.modules:
    shim = types.ModuleType('fcntl')
    def forbidden(*args, **kwargs):
        raise AssertionError('live accounting is outside workflow host tests')
    shim.flock, shim.LOCK_EX, shim.LOCK_UN = forbidden, 2, 8
    sys.modules['fcntl'] = shim

from python.runtime import ControllerBridge, RunStop, TransientTransport
from python.workflow_execution import execute_workflow

IDENTITY = {'run_id': 'workflow-1', 'frame_id': 'F1'}


def operation(role='monitor', token='operation-1', retry=False, evidence=None):
    return {'status': 'operation', **IDENTITY, 'token': token, 'operation': {
        'type': 'role', 'role': role, 'retry_after_retrieval': retry,
        'evidence_ids': evidence or []}}


def done(outcome='completed', reason='end'):
    return {'status': 'done', **IDENTITY, 'outcome': outcome, 'reason': reason}


class ScriptBridge:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
    def call(self, op, **kwargs):
        self.calls.append((op, copy.deepcopy(kwargs)))
        expected, value = self.replies.pop(0)
        assert op == expected, (op, expected)
        if isinstance(value, BaseException):
            raise value
        return copy.deepcopy(value)


class Host:
    def __init__(self, replies=(), mode='enforce'):
        self.config = {'collaboration_evolution': {'mode': mode, 'workflow': {'synthetic': True}}}
        self.mode, self.bridge = 'suz', ScriptBridge(replies)
        self.audit, self.roles = [], []
        self.role_result = True
    def _audit(self, event, data):
        self.audit.append({'event': event, **copy.deepcopy(data)})
    def _role(self, role, *, _workflow):
        self.roles.append(role)
        if isinstance(self.role_result, BaseException):
            raise self.role_result
        _workflow['accepted_value'] = {'synthetic': True}
        return self.role_result


class WorkflowHostTests(unittest.TestCase):
    def test_legacy_and_baseline_issue_no_rpc_or_roles(self):
        for config, mode in [({}, 'suz'), ({'collaboration_evolution': {'mode': 'enforce'}}, 'suz'),
                             ({'collaboration_evolution': {'workflow': {}}}, 'opencua_baseline')]:
            host = Host(); host.config, host.mode = config, mode
            self.assertEqual(execute_workflow(host), {'status': 'disabled'})
            self.assertEqual(host.bridge.calls, [])
            self.assertEqual(host.roles, [])

    def test_native_roles_are_driven_by_controller_order_with_audit(self):
        host = Host([('workflow_start', {'status': 'ready', **IDENTITY}),
            ('workflow_next', operation('monitor')), ('workflow_record', {'status': 'ready'}),
            ('workflow_next', operation('planner', 'operation-2')), ('workflow_record', {'status': 'ready'}),
            ('workflow_next', done())])
        self.assertEqual(execute_workflow(host)['outcome'], 'completed')
        self.assertEqual(host.roles, ['monitor', 'planner'])
        records = [payload['value'] for op, payload in host.bridge.calls if op == 'workflow_record']
        self.assertEqual([value['ok'] for value in records], [True, True])
        self.assertEqual([value['token'] for value in records], ['operation-1', 'operation-2'])
        results = [value for value in host.audit if value['event'] == 'workflow_host_role_result']
        self.assertEqual(results[0]['accepted_value'], {'synthetic': True})
        self.assertEqual(host.audit[-1]['role_operations'], 2)

    def test_failed_role_is_reported_to_failure_branch(self):
        host = Host([('workflow_start', {'status': 'ready', **IDENTITY}),
            ('workflow_next', operation()), ('workflow_record', done())])
        host.role_result = False
        self.assertEqual(execute_workflow(host)['outcome'], 'completed')
        self.assertFalse(host.bridge.calls[-1][1]['value']['ok'])

    def test_controller_abort_is_retained_and_returns_to_main_flow(self):
        host = Host([('workflow_start', {'status': 'ready', **IDENTITY}),
            ('workflow_next', done('aborted', 'step_limit'))])
        self.assertEqual(execute_workflow(host)['outcome'], 'aborted')
        self.assertEqual(host.roles, [])
        self.assertEqual(host.audit[-1]['outcome'], 'aborted')

    def test_shadow_cannot_issue_a_model_call(self):
        host = Host([('workflow_start', done('completed', 'shadow'))], mode='shadow')
        execute_workflow(host)
        self.assertEqual(host.roles, [])
        malformed = Host([('workflow_start', {'status': 'ready', **IDENTITY})], mode='shadow')
        with self.assertRaises(RunStop):
            execute_workflow(malformed)
        self.assertEqual(malformed.roles, [])

    def test_unknown_billing_stop_propagates_without_record_or_retry(self):
        host = Host([('workflow_start', {'status': 'ready', **IDENTITY}),
            ('workflow_next', operation('planner'))])
        error = TransientTransport('synthetic unknown-billing transport', acceptance='unknown')
        host.role_result = error
        with self.assertRaises(TransientTransport) as stopped:
            execute_workflow(host)
        self.assertIs(stopped.exception, error)
        self.assertEqual(host.roles, ['planner'])
        self.assertFalse(any(op == 'workflow_record' for op, _ in host.bridge.calls))
        self.assertFalse(host.audit[-1]['replay_allowed'])

    def test_rpc_transport_stop_propagates_without_retry(self):
        host = Host([('workflow_start', RunStop('lost start response'))])
        with self.assertRaises(RunStop):
            execute_workflow(host)
        self.assertEqual(len(host.bridge.calls), 1)
        self.assertEqual(host.roles, [])

    def test_duplicate_token_and_changed_frame_stop_before_second_role(self):
        for invalid in [operation(), {**operation(token='operation-2'), 'frame_id': 'F2'}]:
            host = Host([('workflow_start', {'status': 'ready', **IDENTITY}),
                ('workflow_next', operation()), ('workflow_record', {'status': 'ready'}),
                ('workflow_next', invalid)])
            with self.assertRaises(RunStop):
                execute_workflow(host)
            self.assertEqual(host.roles, ['monitor'])

    def test_hard_cap_rejects_fourth_operation(self):
        replies = [('workflow_start', {'status': 'ready', **IDENTITY})]
        for number in range(3):
            replies.extend([('workflow_next', operation(token=str(number))),
                            ('workflow_record', {'status': 'ready'})])
        replies.append(('workflow_next', operation(token='fourth')))
        host = Host(replies)
        with self.assertRaises(RunStop):
            execute_workflow(host)
        self.assertEqual(len(host.roles), 3)

    def test_unauthorized_roles_and_retries_fail_before_model_call(self):
        for op in [operation('solver'), operation('critic'), operation('planner', retry=True),
                   operation('monitor', retry=True, evidence=['E1'])]:
            host = Host([('workflow_start', {'status': 'ready', **IDENTITY}), ('workflow_next', op)])
            with self.assertRaises(RunStop):
                execute_workflow(host)
            self.assertEqual(host.roles, [])


class NativeRoleRetryTests(unittest.TestCase):
    def agent(self, evidence=None):
        official = types.SimpleNamespace(OpenCUAAgent=object, project_coordinate_to_absolute_scale=lambda *args: None)
        with patch('python.upstream.load_official', return_value=official):
            from python.suz_agent import SUZAgent
        agent = SUZAgent.__new__(SUZAgent)
        agent.mode = 'suz'
        agent.config = {'role_model': 'synthetic', 'diagnostic_crops': False}
        agent.observation_sync = None
        agent.adaptive_recovery = True
        agent.goal_policy_v061 = False
        agent.max_tokens = 256
        agent.external_critic = None
        agent.failed_role_frames = {('planner', None, 'F1', None)}
        agent._refresh_planner_semantics = lambda: None
        agent.audit, agent.client_calls = [], []
        agent._audit = lambda event, data: agent.audit.append({'event': event, **copy.deepcopy(data)})
        def complete(role, payload):
            agent.client_calls.append(role)
            return '{}'
        agent.client = types.SimpleNamespace(complete=complete)
        payload = {'frame_id': 'F1', 'evidence': evidence or {}, 'verification': {}}
        class Bridge:
            def call(self, op, **kwargs):
                if op == 'context':
                    return {'payload': copy.deepcopy(payload), 'images': [], 'system': 'Synthetic protocol'}
                if op == 'apply':
                    return None
                raise AssertionError(op)
        agent.bridge = Bridge()
        return agent

    def test_same_frame_retry_requires_native_admission_and_supplied_evidence(self):
        for proof in [None, {**IDENTITY, 'retry_after_retrieval': False, 'evidence_ids': ['E1']},
                      {**IDENTITY, 'retry_after_retrieval': True, 'evidence_ids': []},
                      {**IDENTITY, 'retry_after_retrieval': True, 'evidence_ids': ['E2']},
                      {**IDENTITY, 'frame_id': 'F2', 'retry_after_retrieval': True, 'evidence_ids': ['E1']}]:
            agent = self.agent({'E1': {}})
            self.assertFalse(agent._role('planner', _workflow=proof))
            self.assertEqual(agent.client_calls, [])
            self.assertIn(('planner', None, 'F1', None), agent.failed_role_frames)

    def test_evidence_retry_unlocks_only_current_key_once(self):
        agent = self.agent({'E1': {}})
        agent.failed_role_frames.add(('planner', None, 'F0', None))
        proof = {**IDENTITY, 'retry_after_retrieval': True, 'evidence_ids': ['E1']}
        with patch('python.suz_agent.normalize_role_value', side_effect=lambda role, stage, value, context: value):
            self.assertTrue(agent._role('planner', _workflow=proof))
            self.assertEqual(agent.client_calls, ['planner'])
            self.assertIn(('planner', None, 'F0', None), agent.failed_role_frames)
            self.assertEqual(proof['accepted_value'], {})
            agent.failed_role_frames.add(('planner', None, 'F1', None))
            self.assertFalse(agent._role('planner', _workflow=proof))
            self.assertEqual(agent.client_calls, ['planner'])
            self.assertTrue(proof['skipped'])
        self.assertEqual(sum(row['event'] == 'workflow_host_retry' for row in agent.audit), 1)

    def test_graph_planner_has_no_hidden_converter_call(self):
        agent = self.agent({'E1': {}})
        agent.failed_role_frames.clear()
        agent._refresh_planner_semantics = lambda: self.fail('graph must request Converter explicitly')
        proof = {**IDENTITY, 'retry_after_retrieval': False, 'evidence_ids': []}
        with patch('python.suz_agent.normalize_role_value', side_effect=lambda role, stage, value, context: value):
            self.assertTrue(agent._role('planner', _workflow=proof))
        self.assertEqual(agent.client_calls, ['planner'])


class NativeWorkflowBridgeTests(unittest.TestCase):
    """Production Python host, native role parser and Node controller together."""
    IMAGE = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII='

    def setup_agent(self, folder, mode='enforce', bad=False, graph=None):
        graph = graph or {'schema_version': 1, 'hook': 'before_solver', 'entry': 'convert',
            'max_steps': 4, 'max_role_calls': 2, 'nodes': [
                {'id': 'convert', 'type': 'role', 'role': 'converter', 'on_success': 'plan', 'on_failure': 'end'},
                {'id': 'plan', 'type': 'role', 'role': 'planner', 'on_success': 'end', 'on_failure': 'end'},
                {'id': 'end', 'type': 'end'}]}
        program = "import {configId} from './yz_source/src/collaboration-experience.mjs';let s='';for await(const v of process.stdin)s+=v;console.log(configId([],null,JSON.parse(s)));"
        version = subprocess.run(['node', '--input-type=module', '-e', program], cwd=ROOT,
            input=json.dumps(graph), capture_output=True, text=True, check=True).stdout.strip()
        cfg = {'structured_context': True, 'adaptive_recovery': True, 'active_verification': False,
            'route_feedback': False, 'role_model': 'synthetic', 'diagnostic_crops': False,
            'collaboration_evolution': {'schema_version': 1, 'mode': mode, 'version_id': version,
                                      'experiences': [], 'workflow': graph}}
        official = types.SimpleNamespace(OpenCUAAgent=object, project_coordinate_to_absolute_scale=lambda *args: None)
        with patch('python.upstream.load_official', return_value=official):
            from python.suz_agent import SUZAgent
        agent = SUZAgent.__new__(SUZAgent)
        agent.config, agent.mode, agent.run_dir = cfg, 'suz', Path(folder)
        agent.observation_sync = None
        agent.adaptive_recovery, agent.goal_policy_v061 = True, False
        agent.max_tokens, agent.external_critic = 1024, None
        agent.failed_role_frames, agent.model_calls = set(), []
        agent.bridge = ControllerBridge(folder, 'synthetic-workflow', 'Inspect the editor menu', cfg)
        agent.bridge.call('observe', value={'base64': self.IMAGE})
        agent.bridge.call('context', role='critic', stage='plan')
        agent.bridge.call('apply', role='critic', stage='plan', value={'obligations': [
            {'id': 'G1', 'quote': 'editor menu', 'predicate': 'Inspect the visible editor menu'}]})
        def complete(role, payload):
            agent.model_calls.append(role)
            if bad:
                return '{}'
            context = json.loads(payload['messages'][1]['content'][0]['text'])
            if role == 'converter':
                ids = list(context['evidence'])
                value = {'current_state': {'frame_id': context['frame_id'], 'app': 'Synthetic Editor',
                    'surface': 'menu', 'visible_facts': ['Editor menu'], 'unknowns': ['Future menu effects']},
                    'transitions': [{'evidence_id': eid, 'before_frame_id': row['frame_ids'][0],
                        'after_frame_id': row['frame_ids'][1], 'operation': row['action']['description'],
                        'observed_changes': [], 'unchanged': ['Synthetic visual'], 'unknowns': ['Actual persistence']}
                        for eid, row in context['evidence'].items()],
                    'segments': [{'summary': 'Synthetic temporal chunk', 'evidence_ids': ids}] if ids else []}
            else:
                assert role == 'planner'
                value = {'task_model': {'problem': 'Inspect the editor menu', 'environment': 'Synthetic Editor', 'unknowns': []},
                    'new_routes': [{'id': 'N1', 'hypothesis': 'Inspect visible editor menu', 'mechanism': 'menu navigation',
                        'target': 'editor menu', 'steps': ['Inspect the visible menu', 'Read the requested menu entry'], 'progress_signal': 'menu visible',
                        'abandon_when': 'menu unavailable', 'evidence_ids': []}],
                    'evaluations': [{'route_id': 'N1', 'suitability': .8, 'disposition': 'retain',
                        'reason': 'Current menu observation', 'evidence_ids': []}],
                    'reason': 'Inspect current menu', 'evidence_ids': []}
            return json.dumps(value)
        agent.client = types.SimpleNamespace(complete=complete)
        return agent

    def test_native_graph_calls_and_accepts_roles_then_preserves_completion_gate(self):
        with tempfile.TemporaryDirectory() as folder:
            agent = self.setup_agent(folder)
            try:
                result = execute_workflow(agent)
                self.assertEqual(result['outcome'], 'completed')
                self.assertEqual(agent.model_calls, ['converter', 'planner'])
                snapshot = agent.bridge.call('snapshot')
                completed = [row for row in snapshot['events'] if row['type'] == 'workflow_role_completed']
                self.assertEqual([row['role'] for row in completed], ['converter', 'planner'])
                self.assertTrue(all(row['ok'] for row in completed))
                self.assertEqual(snapshot['semanticTrace']['current']['frame_id'], snapshot['current'])
                agent.bridge.call('context', role='solver')
                gate = agent.bridge.call('propose', value={'actions': ['DONE'], 'description': 'Unsupported synthetic completion'})
                self.assertFalse(gate['allowed'])
            finally:
                agent.bridge.close()

    def test_native_shadow_does_not_change_role_state_or_make_calls(self):
        with tempfile.TemporaryDirectory() as folder:
            agent = self.setup_agent(folder, mode='shadow')
            try:
                before = agent.bridge.call('snapshot')
                result = execute_workflow(agent)
                after = agent.bridge.call('snapshot')
                self.assertEqual(result['reason'], 'shadow_no_execution')
                self.assertEqual(agent.model_calls, [])
                for field in ('semanticTrace', 'planner', 'evidence', 'memory', 'activeRoleErrors', 'supplied'):
                    self.assertEqual(before[field], after[field])
            finally:
                agent.bridge.close()

    def test_native_failure_follows_failure_edge_and_keeps_actual_error(self):
        with tempfile.TemporaryDirectory() as folder:
            agent = self.setup_agent(folder, bad=True)
            try:
                execute_workflow(agent)
                self.assertEqual(agent.model_calls, ['converter', 'converter'])  # Original bounded protocol repair.
                snapshot = agent.bridge.call('snapshot')
                self.assertIn('converter', snapshot['activeRoleErrors'])
                completed = [row for row in snapshot['events'] if row['type'] == 'workflow_role_completed']
                self.assertEqual(len(completed), 1)
                self.assertFalse(completed[0]['ok'])
            finally:
                agent.bridge.close()

    def test_native_same_frame_invocation_does_not_replay_roles(self):
        with tempfile.TemporaryDirectory() as folder:
            agent = self.setup_agent(folder)
            try:
                execute_workflow(agent)
                result = execute_workflow(agent)
                self.assertEqual(result['reason'], 'already_run')
                self.assertEqual(agent.model_calls, ['converter', 'planner'])
            finally:
                agent.bridge.close()

    def test_missing_archive_reference_retrieves_evidence_and_unlocks_native_planner(self):
        graph = {'schema_version': 1, 'hook': 'before_solver', 'entry': 'failed',
            'max_steps': 8, 'max_role_calls': 1, 'nodes': [
                {'id': 'failed', 'type': 'branch', 'condition': {'kind': 'role_failed', 'role': 'planner'},
                    'on_true': 'fetch', 'on_false': 'end'},
                {'id': 'fetch', 'type': 'retrieve_evidence', 'source': 'missing_role_evidence',
                    'role': 'planner', 'max_items': 4, 'next': 'available'},
                {'id': 'available', 'type': 'branch', 'condition': {'kind': 'evidence_retrieved'},
                    'on_true': 'retry', 'on_false': 'end'},
                {'id': 'retry', 'type': 'role', 'role': 'planner', 'on_success': 'end', 'on_failure': 'end'},
                {'id': 'end', 'type': 'end'}]}
        with tempfile.TemporaryDirectory() as folder:
            agent = self.setup_agent(folder, graph=graph)
            try:
                self.assertTrue(agent._role('planner'))
                # Only archived, synthetic transitions are used. No environment
                # consumes these proposals and no GUI actions are performed.
                for number in range(9):
                    agent.bridge.call('context', role='solver')
                    agent.bridge.call('propose', value={'actions': [f'pyautogui.click({20 + number},20)'],
                        'description': f'Synthetic temporal location {number}'})
                    agent.bridge.call('observe', value={'base64': self.IMAGE,
                        'receipt': {'status': 'unknown', 'publicMessage': 'Synthetic observation; no GUI execution'}})
                monitor = agent.bridge.call('context', role='monitor')['payload']
                latest = sorted(monitor['evidence'], key=lambda value: int(value[1:]))[-2:]
                agent.bridge.call('apply', role='monitor', value={'verdict': 'stalled',
                    'reason': 'Synthetic unchanged observations', 'evidence_ids': latest, 'memories': []})
                # Flush the existing semantic prerequisite using its normal path,
                # then retain exactly the same failing Planner output for retry.
                agent._refresh_planner_semantics()
                context = agent.bridge.call('context', role='planner')['payload']
                self.assertTrue(context['diagnosis_required'])
                self.assertNotIn('E1', context['evidence'])
                active = context['planner']['active_route']
                mechanism = 'Inspect the alternative export panel'
                candidate = {'new_routes': [{'id': 'N1', 'hypothesis': 'Alternative export panel can expose the target',
                    'mechanism': mechanism, 'target': 'export panel', 'steps': ['Open export panel', 'Inspect target entry'],
                    'progress_signal': 'Target entry visible', 'abandon_when': 'Panel unavailable', 'evidence_ids': ['E1']}],
                    'evaluations': [{'route_id': active['id'], 'suitability': .4, 'disposition': 'retain',
                        'reason': 'Prior route requires checking', 'evidence_ids': ['E1']},
                        {'route_id': 'N1', 'suitability': .9, 'disposition': 'retain',
                         'reason': 'Check alternative path', 'evidence_ids': ['E1']}],
                    'contrast': {'dimension': 'mechanism', 'previous': active['mechanism'], 'next': mechanism,
                        'reason': 'Inspect alternative panel'}, 'reason': 'Reconsider the archived observation',
                    'evidence_ids': ['E1'], 'diagnosis': {'alternatives': [{'hypothesis': 'Relevant evidence omitted',
                        'check': 'Inspect original archived observation', 'difference': 'Use the original observation',
                        'evidence_ids': ['E1']}]}}
                agent.model_calls.clear()
                requests = []
                def complete(role, payload):
                    agent.model_calls.append(role)
                    requests.append(json.loads(payload['messages'][1]['content'][0]['text']))
                    return json.dumps(candidate)
                agent.client = types.SimpleNamespace(complete=complete)
                self.assertFalse(agent._role('planner'))
                failed = agent.bridge.call('snapshot')
                self.assertIn('invalid_ids', failed['activeRoleErrors']['planner']['reason'])
                self.assertIn(('planner', None, failed['current'], None), agent.failed_role_frames)
                self.assertEqual(agent.model_calls, ['planner', 'planner'])
                result = execute_workflow(agent)
                after = agent.bridge.call('snapshot')
                self.assertEqual(result['outcome'], 'completed')
                self.assertEqual(agent.model_calls, ['planner', 'planner', 'planner'])
                self.assertNotIn('planner', after['activeRoleErrors'])
                self.assertEqual(requests[-1]['evidence']['E1'], failed['evidence']['E1'])
                self.assertEqual(requests[-1]['frame_id'], failed['current'])
                self.assertEqual(after['evidence'], failed['evidence'])
                self.assertIsNone(after['pendingAction'])
                self.assertTrue(any(row['type'] == 'workflow_role_requested' and row['retry_after_retrieval']
                                    for row in after['events']))
                audit = [json.loads(row) for row in (Path(folder) / 'agent.jsonl').read_text(encoding='utf-8').splitlines()]
                self.assertEqual(sum(row['event'] == 'workflow_host_retry' for row in audit), 1)
            finally:
                agent.bridge.close()


if __name__ == '__main__':
    unittest.main()
