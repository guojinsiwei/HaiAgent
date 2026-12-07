"""Offline task-end workflow contracts. Fake replies only; no API calls or GUI."""
import copy
import json
from pathlib import Path
import subprocess
import tempfile
import types
import unittest
from test_collaboration_learning import learning, snapshot, config, FakeClient, RecordingRunner, candidate as legacy_candidate


def graph():
    return {'schema_version': 1, 'hook': 'before_solver', 'entry': 'check', 'max_steps': 8,
            'max_role_calls': 1, 'nodes': [
                {'id': 'check', 'type': 'branch', 'condition': {'kind': 'role_failed', 'role': 'planner'},
                 'on_true': 'fetch', 'on_false': 'end'},
                {'id': 'end', 'type': 'end'},
                {'id': 'fetch', 'type': 'retrieve_evidence', 'source': 'missing_role_evidence',
                 'role': 'planner', 'max_items': 4, 'next': 'retry'},
                {'id': 'retry', 'type': 'role', 'role': 'planner', 'on_success': 'end', 'on_failure': 'end'}]}


def workflow_snapshot():
    result = snapshot()
    result['events'].insert(2, {'type': 'role_unavailable', 'role': 'planner',
                                'reason': 'archived evidence missing from role context', 'step': 1})
    return result


def candidate(data):
    return {'experiences': [], 'retire_ids': [], 'reason': 'An offline fixture shows a recoverable role context gap',
            'workflow': graph(), 'workflow_sources': [{'task_id': data['task']['taskId'],
                'snapshot_sha256': data['source_sha256'], 'evidence_ids': [],
                'event_indices': [0, 2], 'outcome': 'unknown'}]}


class WorkflowLearningTests(unittest.TestCase):
    def test_workflow_only_fake_reply_enters_real_store_in_quarantine(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder); registry = directory / 'registry'
            subprocess.run(['node', str(learning.ROOT / 'cli.mjs'), 'init', '--registry', str(registry)],
                           capture_output=True, check=True)
            client = FakeClient(candidate)
            result = learning.learn_from_task(config(registry), directory, client, workflow_snapshot())
            self.assertEqual(result['status'], 'candidate_recorded')
            self.assertFalse(result['activated']); self.assertEqual(len(client.requests), 1)
            self.assertTrue(result['candidate']['quarantined'])
            self.assertEqual(result['candidate']['workflow'], graph())
            self.assertEqual(result['candidate']['experiences'], [])
            state = json.loads((registry / 'experience-store.json').read_bytes())
            self.assertNotEqual(state['active'], result['candidate']['id'])
            data = json.loads((directory / 'collaboration-learning/input.json').read_bytes())
            self.assertIsNone(data['existing_workflow'])
            self.assertIn('workflow-only candidate', client.requests[0][1]['messages'][0]['content'])
            self.assertIn('kind:"task"', client.requests[0][1]['messages'][0]['content'])

    def test_both_new_experience_classes_are_preserved_and_legacy_response_remains_compatible(self):
        for kind in ('task', 'collaboration', None):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as folder:
                directory = Path(folder); runner = RecordingRunner()
                def response(data):
                    result = legacy_candidate(data)
                    if kind: result['experiences'][0]['kind'] = kind
                    return result
                result = learning.learn_from_task(config(directory), directory, FakeClient(response), snapshot(), runner=runner)
                self.assertEqual(result['status'], 'candidate_recorded')
                stored = json.loads((directory / 'collaboration-learning/proposal.json').read_bytes())
                self.assertEqual(stored['experiences'][0].get('kind'), kind)

    def test_input_groups_are_explicit_and_pinned_workflow_and_host_trace_are_preserved(self):
        state = snapshot(); rows = []
        for kind in ('task', 'collaboration', None):
            row = copy.deepcopy(legacy_candidate({'task': {'taskId': 'task'}, 'source_sha256': '0'*64})['experiences'][0])
            row.pop('sources'); row['id'] = str(len(rows))
            if kind: row['kind'] = kind
            rows.append(row)
        state['collaborationEvolution'] = {'workflow': graph(), 'experiences': rows}
        trace = [{'event': 'workflow_host_role_result', 'role': 'planner', 'ok': True, 'frame_id': 'F1'},
                 {'event': 'unrelated', 'data': 'ignored'}]
        data = learning.build_learning_input(state, '0'*64, trace, 64000)
        self.assertEqual(data['existing_workflow'], graph())
        self.assertEqual(data['experience_groups'], {'task': ['0'], 'collaboration': ['1'], 'legacy': ['2']})
        self.assertEqual(data['role_io'], [{'index': 0, 'value': trace[0]}])
        data['existing_workflow']['nodes'].clear()
        self.assertEqual(len(state['collaborationEvolution']['workflow']['nodes']), 4)

    def test_workflow_sources_and_program_schema_are_checked_before_store(self):
        for defect in ('unseen', 'missing_sources', 'action_node', 'bad_kind'):
            with self.subTest(defect=defect), tempfile.TemporaryDirectory() as folder:
                directory = Path(folder); runner = RecordingRunner()
                def response(data):
                    result = candidate(data)
                    if defect == 'unseen': result['workflow_sources'][0]['event_indices'] = [999]
                    elif defect == 'missing_sources': del result['workflow_sources']
                    elif defect == 'action_node': result['workflow']['nodes'][3]['role'] = 'solver'
                    else:
                        result = legacy_candidate(data); result['experiences'][0]['kind'] = 'system'
                    return result
                client = FakeClient(response)
                with self.assertRaises(learning.LearningProtocolError):
                    learning.learn_from_task(config(directory), directory, client, workflow_snapshot(), runner=runner)
                self.assertEqual(len(client.requests), 2)
                self.assertNotIn('propose', [row[2] for row in runner.commands])

    def test_clear_is_a_candidate_and_workflow_is_never_used_as_experience_evidence(self):
        data = learning.build_learning_input(workflow_snapshot(), '0'*64, [], 64000)
        value = candidate(data); value['workflow'] = None
        self.assertIsNone(learning._parse_output(json.dumps(value))['workflow'])
        self.assertEqual(learning._protocol_diagnostics(json.dumps(value), data, workflow_snapshot(), 'node'), [])
        value['workflow_sources'][0]['evidence_ids'] = ['retry']
        with self.assertRaisesRegex(ValueError, 'not supplied'): learning._validate_sources(value, data)

    def test_next_task_learner_receives_pending_collaboration_hypotheses_without_activating_them(self):
        context = {'schema_version': 1, 'active_version_id': 'baseline-registry', 'active_config_id': 'baseline',
                   'hypotheses': [{'status': 'unvalidated_hypothesis', 'candidate_version_id': 'pending-version',
                      'proposal_id': 'pending-proposal', 'experience': {'id': 'note', 'kind': 'collaboration',
                         'lesson': 'An earlier role missed archived evidence', 'sources': [{'task_id': 'older-task'}]}}]}
        class ContextRunner(RecordingRunner):
            def __call__(self, command, **kwargs):
                result = super().__call__(command, **kwargs)
                if command[2] == 'runtime-config':
                    return types.SimpleNamespace(stdout=json.dumps({'config': {'version_id': 'baseline', 'experiences': []},
                        'learning_context': context}))
                return result
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder); client = FakeClient(candidate); runner = ContextRunner()
            result = learning.learn_from_task(config(directory), directory, client, workflow_snapshot(), runner=runner)
            self.assertEqual(result['status'], 'candidate_recorded'); self.assertFalse(result['activated'])
            supplied = json.loads(client.requests[0][1]['messages'][1]['content'])
            self.assertEqual(supplied['learning_context'], context)
            self.assertEqual(supplied['existing_experiences'], [])
            self.assertIn('--learning-context', runner.commands[1])
            self.assertIn('not adopted rules', client.requests[0][1]['messages'][0]['content'])

    def test_pending_notes_have_a_separate_whole_record_input_budget(self):
        context = {'schema_version': 1, 'active_version_id': 'base', 'active_config_id': 'base',
                   'hypotheses': [{'status': 'unvalidated_hypothesis', 'experience': {'lesson': 'x' * 1200},
                      'candidate_version_id': str(index), 'proposal_id': str(index)} for index in range(8)]}
        data = learning.build_learning_input(workflow_snapshot(), '0'*64, [], 8000, context)
        self.assertEqual(len(data['learning_context']['hypotheses']), 1)
        self.assertEqual(data['coverage']['collaboration_hypotheses_omitted'], 7)
        self.assertFalse(data['coverage']['complete'])
        self.assertLessEqual(len(learning._bytes(data).decode('utf-8')), 8000)
        self.assertEqual(len(data['learning_context']['hypotheses'][0]['experience']['lesson']), 1200)


if __name__ == '__main__': unittest.main()
