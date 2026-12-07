"""Synthetic offline fixtures: no model network, no GUI, no promotion evidence."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest

MODULE = Path(__file__).resolve().parents[1] / 'yz_source/python/collaboration_learning.py'
spec = importlib.util.spec_from_file_location('collaboration_learning', MODULE)
learning = importlib.util.module_from_spec(spec)
spec.loader.exec_module(learning)


def snapshot():
    return {'taskId': 'synthetic-task', 'instruction': 'Find settings', 'step': 1,
            'current': 'F1', 'halted': 'prediction limit reached',
            'events': [{'type': 'role_applied', 'role': 'planner', 'step': 0},
                       {'type': 'role_applied', 'role': 'monitor', 'step': 1},
                       {'type': 'halt', 'step': 1, 'reason': 'prediction limit reached'}],
            'evidence': {'E1': {'executed': True, 'complete': True, 'receipt_status': 'unknown'}}}


def config(directory, **extra):
    return {'role_model': 'synthetic-model', 'max_output_tokens': 4096,
            'collaboration_learning': {'enabled': True, 'registry_dir': str(directory), **extra}}


def candidate(data):
    return {'experiences': [{'condition': 'An entry point may require authentication',
                            'avoid_when': 'Authentication is visibly established',
                            'lesson': 'Verify the prerequisite before repeating an ineffective route',
                            'roles': {'planner': 'Specify the prerequisite', 'solver': 'Inspect it',
                                      'monitor': 'Report what the current evidence establishes'},
                            'signals': ['authentication', 'entry point'],
                            'sources': [{'task_id': data['task']['taskId'],
                                         'snapshot_sha256': data['source_sha256'],
                                         'evidence_ids': ['E1'], 'event_indices': [1], 'outcome': 'unknown'}]}],
            'retire_ids': [], 'reason': 'A candidate from a synthetic trajectory'}


class FakeClient:
    testing = True

    def __init__(self, responder=None):
        self.calls = {}
        self.requests = []
        self.responder = responder or candidate

    def complete(self, role, payload):
        self.requests.append((role, payload))
        self.calls[1] = {'role': role, 'status': 'settled', 'charge_cny': 0, 'synthetic': True}
        data = json.loads(payload['messages'][1]['content'])
        return json.dumps(self.responder(data))


class RecordingRunner:
    def __init__(self):
        self.commands = []

    def __call__(self, command, **kwargs):
        self.commands.append(command)
        if command[2] == 'runtime-config':
            return types.SimpleNamespace(stdout=json.dumps({'config': {'version_id': 'baseline', 'experiences': []}}))
        return types.SimpleNamespace(stdout=json.dumps({'id': 'synthetic-candidate'}))


class LearningTests(unittest.TestCase):
    def test_disabled_or_live_task_has_no_call_or_registry_write(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            client, runner = FakeClient(), RecordingRunner()
            self.assertEqual(learning.learn_from_task({}, directory, client, snapshot(), runner=runner)['status'], 'disabled')
            state = snapshot(); state['halted'] = None
            self.assertEqual(learning.learn_from_task(config(directory), directory, client, state, runner=runner)['status'], 'skipped')
            self.assertEqual(client.requests, [])
            self.assertEqual(runner.commands, [])
            self.assertFalse((directory / 'collaboration-learning').exists())

    def test_candidate_preserves_raw_files_and_is_not_activated(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            client, runner = FakeClient(), RecordingRunner()
            result = learning.learn_from_task(config(directory), directory, client, snapshot(), runner=runner)
            self.assertEqual(result['status'], 'candidate_recorded')
            self.assertFalse(result['activated'])
            self.assertEqual([row[2] for row in runner.commands], ['ingest', 'runtime-config', 'propose'])
            self.assertIn('synthetic', runner.commands[0])
            self.assertEqual(client.requests[0][0], 'collaboration_learning')
            archive = directory / 'collaboration-learning'
            proposal = json.loads((archive / 'proposal.json').read_text())
            self.assertEqual(proposal['analysis']['provenance'], 'synthetic')
            for field, filename in [('request', 'request.json'), ('response', 'response.txt')]:
                self.assertEqual(proposal['analysis'][field + '_sha256'], learning._hash((archive / filename).read_bytes()))
            self.assertIsNone(json.loads((archive / 'input.json').read_text())['official_success'])
            self.assertEqual(len(json.loads((archive / 'ledger.json').read_text())['calls']), 1)
            repeated = learning.learn_from_task(config(directory), directory, client, snapshot(), runner=runner)
            self.assertEqual(repeated['status'], 'skipped')
            self.assertEqual(len(client.requests), 1)

    def test_source_reference_not_seen_by_model_is_rejected_before_propose(self):
        def bad(data):
            result = candidate(data)
            result['experiences'][0]['sources'][0]['event_indices'] = [99]
            return result
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            client, runner = FakeClient(bad), RecordingRunner()
            with self.assertRaisesRegex(ValueError, 'not supplied'):
                learning.learn_from_task(config(directory), directory, client, snapshot(), runner=runner)
            self.assertEqual([row[2] for row in runner.commands], ['ingest', 'runtime-config'])
            self.assertTrue((directory / 'collaboration-learning/response.txt').exists())
            self.assertEqual(json.loads((directory / 'collaboration-learning/status.json').read_text())['status'], 'failed')

    def test_no_candidate_is_a_valid_outcome(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            client = FakeClient(lambda data: {'experiences': [], 'retire_ids': [], 'reason': 'Insufficient evidence'})
            runner = RecordingRunner()
            result = learning.learn_from_task(config(directory), directory, client, snapshot(), runner=runner)
            self.assertEqual(result['status'], 'no_candidate')
            self.assertEqual(len(runner.commands), 2)

    def test_large_input_retains_whole_indexed_rows_and_reports_omissions(self):
        state = snapshot()
        state['events'] = [{'type': 'role_applied', 'step': index, 'note': 'x' * 400} for index in range(100)]
        audit = [{'event': 'collaboration_role_input', 'payload': {'original': 'y' * 300,
                  'dataUrl': 'data:secret-image'}} for _ in range(100)]
        result = learning.build_learning_input(state, 'a' * 64, audit, 4096)
        self.assertLessEqual(len(learning._bytes(result).decode()), 4096)
        self.assertFalse(result['coverage']['complete'])
        self.assertGreater(result['coverage']['events_omitted'], 0)
        self.assertEqual(result['coverage']['events_omitted'] + len(result['events']), 100)
        for row in result['events']:
            self.assertEqual(row['value'], state['events'][row['index']])
        self.assertNotIn('secret-image', json.dumps(result))
        self.assertTrue(result['events'] and result['role_io'] and result['evidence'])

    def test_header_cannot_be_silently_truncated(self):
        state = snapshot(); state['instruction'] = 'x' * 10000
        with self.assertRaisesRegex(ValueError, 'input cap'):
            learning.build_learning_input(state, 'a' * 64, [], 4096)

    def test_full_experience_library_still_leaves_room_for_trajectory(self):
        state = snapshot()
        records = [dict(id=str(index), condition='c' * 500, avoid_when='a' * 500,
                        lesson='l' * 800, roles={role: 'g' * 600 for role in ['planner', 'solver', 'monitor']},
                        signals=['s' * 100 + str(index)]) for index in range(64)]
        state['collaborationEvolution'] = {'experiences': records}
        state['events'].append({'type': 'collaboration_exposure', 'delivered': True, 'experience_ids': ['63']})
        result = learning.build_learning_input(state, 'a' * 64, [], 80000)
        self.assertLessEqual(len(learning._bytes(result).decode()), 80000)
        self.assertEqual(result['existing_experiences'][0]['id'], '63')
        self.assertGreater(result['coverage']['existing_experiences_omitted'], 0)
        self.assertEqual(result['coverage']['existing_experiences_total'], 64)
        self.assertTrue(result['events'] and result['evidence'])

    def test_stale_version_preserves_source_without_model_call(self):
        with tempfile.TemporaryDirectory() as folder:
            directory, client, runner = Path(folder), FakeClient(), RecordingRunner()
            state = snapshot(); state['collaborationEvolution'] = {'version_id': 'older', 'experiences': []}
            result = learning.learn_from_task(config(directory), directory, client, state, runner=runner)
            self.assertEqual(result['status'], 'stale_version')
            self.assertEqual(client.requests, [])
            self.assertEqual([row[2] for row in runner.commands], ['ingest', 'runtime-config'])
            self.assertTrue((directory / 'collaboration-learning/source.json').exists())

    def test_invalid_configuration_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            for options in [{'max_input_chars': True}, {'max_input_chars': 4000},
                            {'max_output_tokens': 9000}, {'registry_dir': 'relative'}, {'enabled': 'yes'}]:
                with self.subTest(options=options), self.assertRaises(ValueError):
                    learning.validate_learning_config(config(Path(folder), **options))

    def test_failed_ingest_never_calls_model(self):
        def failure(*args, **kwargs):
            raise subprocess.CalledProcessError(1, args[0])
        with tempfile.TemporaryDirectory() as folder:
            directory, client = Path(folder), FakeClient()
            with self.assertRaises(subprocess.CalledProcessError):
                learning.learn_from_task(config(directory), directory, client, snapshot(), runner=failure)
            self.assertEqual(client.requests, [])
            self.assertTrue((directory / 'collaboration-learning/status.json').exists())

    def test_model_error_is_recorded_and_not_retried_by_learner(self):
        def failure(data):
            raise RuntimeError('synthetic provider failure')
        with tempfile.TemporaryDirectory() as folder:
            directory, client = Path(folder), FakeClient(failure)
            with self.assertRaises(RuntimeError):
                learning.learn_from_task(config(directory), directory, client, snapshot(), runner=RecordingRunner())
            result = learning.learn_from_task(config(directory), directory, client, snapshot(), runner=RecordingRunner())
            self.assertEqual(result['status'], 'skipped')
            self.assertEqual(len(client.requests), 1)

    def test_actual_cli_candidate_round_trip_is_quarantined(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            registry = directory / 'registry'
            initialized = subprocess.run(['node', str(learning.ROOT / 'cli.mjs'), 'init',
                '--registry', str(registry)], check=True, capture_output=True, text=True, encoding='utf-8')
            initial_active = json.loads(initialized.stdout)['active']
            result = learning.learn_from_task(config(registry), directory, FakeClient(), snapshot())
            self.assertEqual(result['status'], 'candidate_recorded')
            state = json.loads(subprocess.run(['node', str(learning.ROOT / 'cli.mjs'), 'status',
                '--registry', str(registry)], check=True, capture_output=True, text=True, encoding='utf-8').stdout)
            self.assertEqual(state['active'], initial_active)
            self.assertEqual(len(state['versions']), 2)
            runtime = json.loads(subprocess.run(['node', str(learning.ROOT / 'cli.mjs'), 'runtime-config',
                '--registry', str(registry)], check=True, capture_output=True, text=True, encoding='utf-8').stdout)
            self.assertEqual(runtime['config']['experiences'], [])
            self.assertTrue(result['candidate']['quarantined'])
            # Task B explicitly loads this synthetic candidate in evaluation mode.
            # This proves plumbing only; the active production version stays empty.
            base = directory / 'base.json'
            base.write_text(json.dumps({'structured_context': True, 'adaptive_recovery': True,
                'active_verification': False, 'route_feedback': False}), encoding='utf-8')
            prepared = directory / 'candidate.json'
            subprocess.run(['node', str(learning.ROOT / 'cli.mjs'), 'prepare', '--registry', str(registry),
                '--base-config', str(base), '--out', str(prepared), '--mode', 'enforce',
                '--version', result['candidate']['id'], '--evaluation', 'yes'],
                check=True, capture_output=True, text=True, encoding='utf-8')
            sys.path.insert(0, str(learning.ROOT / 'yz_source'))
            if os.name == 'nt' and 'fcntl' not in sys.modules:
                # Import-only shim; any accidental live accounting fails this test.
                shim = types.ModuleType('fcntl')
                def forbidden(*args, **kwargs):
                    raise AssertionError('live accounting is outside this synthetic bridge test')
                shim.flock, shim.LOCK_EX, shim.LOCK_UN = forbidden, 2, 8
                sys.modules['fcntl'] = shim
            from python.collaboration_config import resolve_collaboration_config
            from python.runtime import ControllerBridge
            task_b = directory / 'task-b'
            resolved = resolve_collaboration_config(json.loads(prepared.read_text()), task_b)
            bridge = ControllerBridge(task_b, 'synthetic-new-task',
                'Inspect the authentication entry point', resolved)
            try:
                state_b = bridge.call('snapshot')
                self.assertEqual(state_b['evidence'], {})
                self.assertEqual(state_b['memory']['items'], [])
                self.assertEqual(state_b['transitions'], [])
                self.assertEqual(state_b['collaboration']['handoffs'], [])
                image = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII='
                bridge.call('observe', value={'base64': image})
                planner = bridge.call('context', role='planner')['payload']
                solver = bridge.call('context', role='solver')['payload']
                self.assertEqual(planner['collaboration']['experiences'][0]['instruction'], 'Specify the prerequisite')
                self.assertEqual(solver['collaboration']['experiences'][0]['instruction'], 'Inspect it')
                self.assertNotIn('sources', planner['collaboration']['experiences'][0])
                self.assertEqual(planner['evidence'], {})
                self.assertEqual(solver['memory'], [])
            finally:
                bridge.close()


if __name__ == '__main__':
    unittest.main()
