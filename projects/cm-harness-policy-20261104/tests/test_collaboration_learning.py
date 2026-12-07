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
from unittest.mock import patch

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
        self.calls[len(self.calls)+1] = {'role': role, 'status': 'settled', 'charge_cny': 0, 'synthetic': True}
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
    def legacy_failure(self,directory):
        sys.path.insert(0,str(learning.ROOT/'yz_source'))
        if os.name=='nt' and 'fcntl' not in sys.modules:
            shim=types.ModuleType('fcntl')
            def forbidden(*args,**kwargs):raise AssertionError('no shared live accounting in synthetic test')
            shim.flock,shim.LOCK_EX,shim.LOCK_UN=forbidden,2,8;sys.modules['fcntl']=shim
        from python.runtime import MeteredClient
        cfg=config(directory/'registry')
        cfg.update(task_id='synthetic-task',budget_cny=1.5,input_cny_per_million=1,output_cny_per_million=1,
                   max_input_tokens=20000,max_requests=2,max_seconds=60,allow_live=False)
        (directory/'run-config.json').write_text(json.dumps(cfg))
        subprocess.run(['node',str(learning.ROOT/'cli.mjs'),'init','--registry',cfg['collaboration_learning']['registry_dir']],
                       check=True,capture_output=True,text=True)
        def sender(payload):
            value=candidate(json.loads(payload['messages'][1]['content']));value['notes']=''
            return {'usage':{'prompt_tokens':10,'completion_tokens':10},'choices':[{'finish_reason':'stop','message':{'content':json.dumps(value)}}]}
        client=MeteredClient(cfg,directory,sender=sender)
        with patch.object(learning,'_one_protocol_repair',side_effect=learning.LearningProtocolError('legacy implementation had no repair')):
            with self.assertRaises(learning.LearningProtocolError):learning.learn_from_task(cfg,directory,client,snapshot())
        return cfg,MeteredClient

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
            self.assertEqual(len(client.requests),2)
            self.assertTrue((directory/'collaboration-learning/repair-error.json').exists())

    def test_one_protocol_repair_reports_all_defects_and_binds_final_native_request(self):
        with tempfile.TemporaryDirectory() as folder:
            directory=Path(folder);seen=[0]
            def responder(data):
                seen[0]+=1;result=candidate(data)
                if seen[0]==1:
                    result['notes']='';result['experiences'][0]['avoid_when']='x'*501
                    result['experiences'][0]['signals']=['x'*101]
                    result['experiences'][0]['sources'][0]['event_indices']=[99]
                return result
            client,runner=FakeClient(responder),RecordingRunner()
            result=learning.learn_from_task(config(directory),directory,client,snapshot(),runner=runner)
            self.assertTrue(result['protocol_repaired']);self.assertEqual(len(client.requests),2)
            self.assertEqual(client.requests[1][0],'collaboration_learning_repair')
            first,second=[row[1] for row in client.requests]
            self.assertEqual(first['messages'][1],second['messages'][1]);self.assertEqual(len(second['messages']),2)
            for detail in ('notes','501','101','99','eligible_accepted_event_indices','SHORT semantic retrieval'):
                self.assertIn(detail,second['messages'][0]['content'])
            archive=directory/'collaboration-learning';proposal=json.loads((archive/'proposal.json').read_text())
            self.assertEqual(Path(proposal['analysis']['request_path']),archive/'repair-request.json')
            self.assertEqual(proposal['analysis']['response_sha256'],learning._hash((archive/'repair-response.txt').read_bytes()))
            self.assertIn('notes',json.loads((archive/'response.txt').read_text()))
            self.assertEqual(len(json.loads((archive/'ledger.json').read_text())['calls']),2)

    def test_native_accepted_reference_list_excludes_critic_and_halt(self):
        state=snapshot();state['events'].insert(2,{'type':'role_applied','role':'critic','step':1})
        data=learning.build_learning_input(state,'a'*64,[],80000)
        self.assertEqual(learning._eligible_indices(state,data),[0,1])
        data['events']=[data['events'][1],data['events'][2],data['events'][3]]
        self.assertEqual(learning._eligible_indices(state,data),[1])

    def test_explicit_repair_reopens_old_meter_and_never_repeats_first_call(self):
        with tempfile.TemporaryDirectory() as folder:
            directory=Path(folder);cfg,Meter= self.legacy_failure(directory)
            archive=directory/'collaboration-learning';original=(archive/'response.txt').read_bytes()
            sent=[]
            def sender(payload):
                sent.append(payload);value=candidate(json.loads(payload['messages'][1]['content']))
                return {'usage':{'prompt_tokens':12,'completion_tokens':11},'choices':[{'finish_reason':'stop','message':{'content':json.dumps(value)}}]}
            client=Meter(cfg,directory,sender=sender);prior=client.spent
            self.assertEqual(len(client.calls),1)
            result=learning.repair_failed_learning(cfg,directory,client=client)
            self.assertEqual(result['status'],'candidate_recorded');self.assertTrue(result['candidate']['quarantined'])
            self.assertEqual(len(sent),1);self.assertEqual(len(client.calls),2);self.assertGreater(client.spent,prior)
            self.assertEqual((archive/'response.txt').read_bytes(),original)
            final=json.loads((archive/'proposal.json').read_text())
            self.assertEqual(final['analysis']['request_sha256'],learning._hash((archive/'repair-request.json').read_bytes()))
            self.assertEqual(learning.repair_failed_learning(cfg,directory,client=client)['status'],'skipped')
            self.assertEqual(len(sent),1)
            self.assertEqual(json.loads((archive/'repair-ledger.json').read_text())['total_accounted_cny'],client.spent)

    def test_explicit_repair_refuses_larger_budget_and_tampered_old_output(self):
        with tempfile.TemporaryDirectory() as folder:
            directory=Path(folder);cfg,Meter=self.legacy_failure(directory)
            client=Meter(cfg,directory,sender=lambda payload:self.fail('invalid repair sent a request'))
            increased={**cfg,'budget_cny':2}
            with self.assertRaisesRegex(ValueError,'retain original'):
                learning.repair_failed_learning(increased,directory,client=client)
            archive=directory/'collaboration-learning'
            (archive/'response.txt').write_text((archive/'response.txt').read_text()+' ')
            with self.assertRaisesRegex(ValueError,'absent from the settled native model archive'):
                learning.repair_failed_learning(cfg,directory,client=client)
            self.assertFalse((archive/'repair-attempt.json').exists());self.assertEqual(len(client.calls),1)

    def test_explicit_repair_refuses_uncertain_accounting(self):
        with tempfile.TemporaryDirectory() as folder:
            directory=Path(folder);cfg,Meter=self.legacy_failure(directory)
            rows=[json.loads(line) for line in (directory/'cost-ledger.jsonl').read_text().splitlines()]
            rows[-1]['status']='reserved'
            (directory/'cost-ledger.jsonl').write_text('\n'.join(json.dumps(row) for row in rows)+'\n')
            client=Meter(cfg,directory,sender=lambda payload:self.fail('uncertain accounting sent request'))
            with self.assertRaisesRegex(ValueError,'completely settled'):
                learning.repair_failed_learning(cfg,directory,client=client)
            self.assertEqual(len(client.calls),1)

    def test_repair_cannot_exceed_original_native_request_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            directory=Path(folder);cfg,Meter=self.legacy_failure(directory)
            # Both persisted config and native meter declare the original one-call bound.
            cfg['max_requests']=1;(directory/'run-config.json').write_text(json.dumps(cfg))
            client=Meter(cfg,directory,sender=lambda payload:self.fail('request cap was bypassed'))
            from python.runtime import RunStop
            with self.assertRaisesRegex(RunStop,'request limit'):
                learning.repair_failed_learning(cfg,directory,client=client)
            self.assertEqual(len(client.calls),1)
            self.assertTrue((directory/'collaboration-learning/repair-attempt.json').exists())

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
