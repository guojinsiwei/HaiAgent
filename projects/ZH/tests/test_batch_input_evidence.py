import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'yz_source'))
from python.batch_learning import build_batch_input, build_evidence_input, learn_batch
from python.collaboration_learning import _bytes, _hash, _command


class BatchInputEvidenceTests(unittest.TestCase):
    def snapshot(self, task_id='training-a'):
        return {
            'taskId': task_id, 'instruction': 'Check the configured setting.',
            'halted': 'transport_error', 'step': 4,
            'collaborationEvolution': {'version_id': 'same', 'experiences': [],
                'workflow': {'hook': 'agent_main'}},
            'events': [
                {'type': 'role_applied', 'role': 'planner', 'step': 0},
                {'type': 'main_workflow_step', 'step': 0},
                {'type': 'action_dispatched', 'step': 1},
                {'type': 'role_rejected', 'role': 'monitor', 'step': 1},
                {'type': 'main_workflow_step', 'step': 3},
                {'type': 'role_applied', 'role': 'monitor', 'step': 3},
                {'type': 'collaboration_role_accepted', 'role': 'monitor', 'step': 3},
                {'type': 'halt', 'reason': 'transport_error',
                 'detail': 'recovery attempt limit reached'},
            ],
            'evidence': {
                'E3': {'executed': True, 'complete': True, 'receipt_status': 'success'},
                'E4': {'executed': True, 'complete': True, 'receipt_status': 'success'},
            },
            'feedback': [
                {'role': 'planner', 'step': 0, 'next': 'Check the setting'},
                {'role': 'monitor', 'step': 3, 'latest_action': {
                    'evidence_id': 'E3', 'outcome': 'effective', 'reason': 'The setting is visible.'}},
            ],
        }

    def evidence_input(self, snapshot, limit=24000):
        return build_evidence_input(snapshot, _hash(_bytes(snapshot)), limit)

    def test_exact_feedback_and_each_evidence_outcome_have_original_anchors(self):
        snapshot = self.snapshot()
        frozen = copy.deepcopy(snapshot)
        data = self.evidence_input(snapshot)
        self.assertEqual(data['feedback'], [{'index': 1, 'value': snapshot['feedback'][1]}])
        self.assertEqual(data['outcome_support'], [
            {'evidence_id': 'E3', 'allowed_outcomes': ['unknown', 'effective'],
             'supports': [{'outcome': 'effective', 'feedback_index': 1, 'event_indices': [5, 6]}]},
            {'evidence_id': 'E4', 'allowed_outcomes': ['unknown'], 'supports': []},
        ])
        self.assertEqual(snapshot, frozen)
        self.assertEqual(data['source_sha256'], _hash(_bytes(frozen)))

    def test_no_outcome_from_rejected_monitor_wrong_step_or_bad_receipt(self):
        for mode in ['rejected', 'wrong_step', 'incomplete', 'not_executed', 'failed_receipt']:
            with self.subTest(mode=mode):
                snapshot = self.snapshot()
                if mode == 'rejected':
                    snapshot['events'][5]['type'] = 'role_rejected'
                    snapshot['events'][6]['type'] = 'role_rejected'
                if mode == 'wrong_step': snapshot['feedback'][1]['step'] = 99
                if mode == 'incomplete': snapshot['evidence']['E3']['complete'] = False
                if mode == 'not_executed': snapshot['evidence']['E3']['executed'] = False
                if mode == 'failed_receipt': snapshot['evidence']['E3']['receipt_status'] = 'error'
                data = self.evidence_input(snapshot)
                self.assertEqual(data['outcome_support'][0]['allowed_outcomes'], ['unknown'])
                self.assertEqual(data['outcome_support'][0]['supports'], [])

    def test_clipping_preserves_feedback_and_citation_indices_as_whole_records(self):
        snapshot = self.snapshot()
        # Older Monitor output would otherwise be crowded out by large role input.
        snapshot['events'].insert(7, {'type': 'main_workflow_role_input', 'step': 4, 'text': 'x' * 30000})
        snapshot['feedback'][1]['explanation'] = 'Full explanation. ' * 15
        data = self.evidence_input(snapshot, 4096)
        self.assertLessEqual(len(_bytes(data).decode('utf-8')), 4096)
        self.assertEqual(data['feedback'][0]['value'], snapshot['feedback'][1])
        self.assertEqual(data['outcome_support'][0]['supports'][0]['event_indices'], [5, 6])
        self.assertEqual(data['terminal_facts'], {'halted': 'transport_error', 'halt_event_indices': [8]})
        self.assertGreater(data['coverage']['events_omitted'], 0)
        self.assertEqual(data['coverage']['feedback_omitted'], 0)
        for row in data['events']:
            self.assertEqual(row['value'], snapshot['events'][row['index']])

    def test_oversized_feedback_is_omitted_whole_and_cannot_support_outcome(self):
        snapshot = self.snapshot()
        snapshot['feedback'][1]['explanation'] = 'x' * 20000
        data = self.evidence_input(snapshot, 4096)
        self.assertEqual(data['feedback'], [])
        self.assertEqual(data['coverage']['feedback_total'], 1)
        self.assertEqual(data['coverage']['feedback_omitted'], 1)
        self.assertEqual(data['outcome_support'][0]['allowed_outcomes'], ['unknown'])

    def test_terminal_facts_do_not_infer_retry_counts_or_timeout_cause(self):
        data = self.evidence_input(self.snapshot())
        self.assertEqual(data['terminal_facts'], {'halted': 'transport_error', 'halt_event_indices': [7]})
        self.assertNotIn('retry_count', data['terminal_facts'])
        self.assertNotIn('timeout_cause', data['terminal_facts'])

    def batch(self):
        snapshots = [self.snapshot('training-a'), self.snapshot('training-b')]
        manifest = {'tasks': [{'id': s['taskId'], 'split': 'train', 'domain': str(i)}
                              for i, s in enumerate(snapshots)],
                    'evolution_plan': {'min_distinct_training_tasks': 2, 'min_domains': 2}}
        sources = [{'task_id': s['taskId'], 'snapshot': s, 'snapshot_sha256': _hash(_bytes(s))}
                   for s in snapshots]
        return manifest, sources

    def test_all_batch_trajectories_have_separate_feedback_contracts(self):
        manifest, sources = self.batch()
        sources[1]['snapshot']['feedback'][1]['latest_action']['outcome'] = 'ineffective'
        sources[1]['snapshot_sha256'] = _hash(_bytes(sources[1]['snapshot']))
        data = build_batch_input(manifest, sources)
        self.assertEqual(data['outcome_support'][0]['allowed_outcomes'], ['unknown', 'effective'])
        other = data['batch_trajectories'][0]
        self.assertEqual(other['outcome_support'][0]['allowed_outcomes'], ['unknown', 'ineffective'])
        self.assertEqual(other['source_sha256'], sources[1]['snapshot_sha256'])

    def test_pending_collaboration_notes_are_shared_once_with_whole_record_limits(self):
        manifest, sources = self.batch()
        historical=self.snapshot('older-task')
        historical_sha=_hash(_bytes(historical))
        manifest['tasks'].append({'id':'older-task','split':'train','domain':'0'})
        context = {'schema_version': 1, 'active_version_id': 'base', 'active_config_id': 'same',
                   'hypotheses': [{'status': 'unvalidated_hypothesis', 'candidate_version_id': str(i),
                       'proposal_id': str(i), 'experience': {'id': str(i), 'kind': 'collaboration',
                           'lesson': 'x' * 1200, 'sources': [{'task_id': 'older-task',
                               'snapshot_sha256':historical_sha,'event_indices':[0,1],
                               'evidence_ids':[],'outcome':'unknown'}]}}
                       for i in range(12)]}
        frozen = copy.deepcopy(context)
        data = build_batch_input(manifest, sources, per_task_chars=8000, learning_context=context,
            historical_sources=[{'task_id':'older-task','snapshot':historical,'snapshot_sha256':historical_sha}])
        self.assertEqual(context, frozen)
        self.assertEqual(data['learning_context']['hypotheses'], context['hypotheses'])
        self.assertEqual(data['coverage']['collaboration_hypotheses_omitted'], 0)
        self.assertEqual(data['history_coverage']['historical_sources_supplied'],1)
        self.assertEqual(data['historical_reference_contracts'][0]['task_id'],'older-task')
        self.assertEqual(data['existing_experiences'], [])
        self.assertNotIn('learning_context', data['batch_trajectories'][0])
        self.assertNotIn('older-task', [c['task_id'] for c in data['batch_reference_contracts']])
        self.assertLessEqual(len(_bytes(data).decode('utf-8')), 240000)

    def test_next_batch_receives_unpublished_notes_and_store_inherits_their_sources(self):
        # Disposable offline contract fixture: the client returns scripted output;
        # provenance labels exercise store integrity, never real model performance.
        tmp_root = Path(__file__).resolve().parents[1] / '.test-tmp'
        tmp_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=tmp_root) as tmp:
            root = Path(tmp)
            registry = str(root / 'registry')
            initial = _command('node', 'init', registry, '--main-workflow', 'yes')
            current = _command('node', 'runtime-config', registry, '--mode', 'enforce')['config']
            config = {'batch_registry': registry, 'role_model': 'offline-contract-fixture',
                      'max_output_tokens': 1000}

            task_pool=[]
            def batch_files(prefix):
                manifest, sources = self.batch()
                filenames = []
                for index, row in enumerate(sources):
                    snapshot = row['snapshot']
                    snapshot['taskId'] = prefix + str(index)
                    snapshot['collaborationEvolution'] = copy.deepcopy(current)
                    manifest['tasks'][index]['id'] = snapshot['taskId']
                    file = root / (snapshot['taskId'] + '.json')
                    file.write_bytes(_bytes(snapshot))
                    filenames.append(file)
                task_pool.extend(manifest['tasks'])
                manifest['tasks']=copy.deepcopy(task_pool)
                return manifest, filenames

            class FixtureClient:
                testing = False
                def __init__(self, graph=False):
                    self.graph = graph
                    self.inputs = []
                def complete(self, purpose, payload):
                    data = json.loads(payload['messages'][1]['content'])
                    self.inputs.append(data)
                    citations = [{'task_id': d['task']['taskId'], 'snapshot_sha256': d['source_sha256'],
                                  'event_indices': [0, 1], 'evidence_ids': [], 'outcome': 'unknown'}
                                 for d in [data] + data['batch_trajectories']]
                    result = {'experiences': [], 'retire_ids': [], 'reason': 'Offline source inheritance fixture',
                              'workflow_decision':{'action':'change' if self.graph else 'no_change',
                                  'reason':'Synthetic explicit graph review'}}
                    if self.graph:
                        # A single current task plus the same issue from an older
                        # batch can support a graph candidate using original IDs.
                        historical=next((h for h in data['historical_trajectories']
                            if h['source_sha256'] in data.get('retrieved_history_sha256',[])),
                            data['historical_trajectories'][0])
                        indices=[i for i in (0,1) if any(row['index']==i for row in historical['events'])]
                        citations=citations[:1]+[{'task_id':historical['task']['taskId'],
                            'snapshot_sha256':historical['source_sha256'],
                            'event_indices':indices,'evidence_ids':[],'outcome':'unknown'}]
                        workflow = copy.deepcopy(data['existing_workflow'])
                        node = next(n for n in workflow['nodes'] if n['id'] == 'monitor_needed')
                        node['condition'] = {'kind': 'role_failed', 'role': 'converter'}
                        result.update(workflow=workflow, workflow_sources=citations)
                    else:
                        result['experiences'] = [{'kind': 'collaboration',
                            'condition': 'Repeated interpretation at a role handoff',
                            'avoid_when': 'The current evidence conflicts',
                            'lesson': 'Consider whether both roles need the same interpretation',
                            'roles': {'planner': 'Inspect the handoff', 'solver': 'Use current evidence',
                                      'monitor': 'Check unresolved conflicts'},
                            'signals': ['role handoff'], 'sources': citations}]
                    return json.dumps(result)

            manifest, files = batch_files('older-')
            first = learn_batch(config, manifest, files, root / 'first', FixtureClient())
            self.assertEqual(first['status'], 'candidate_recorded')
            context = _command('node', 'learning-context', registry)
            self.assertEqual(len(context['hypotheses']), 1)
            manifest, files = batch_files('current-')
            client = FixtureClient(graph=True)
            result = learn_batch(config, manifest, files, root / 'second', client)
            self.assertEqual(result['status'], 'candidate_recorded')
            self.assertFalse(result['activated'])
            self.assertEqual(len(client.inputs), 1)
            self.assertEqual(client.inputs[0]['learning_context'], context)
            self.assertEqual(client.inputs[0]['existing_experiences'], [])
            self.assertNotIn('learning_context', client.inputs[0]['batch_trajectories'][0])
            self.assertEqual(len(client.inputs[0]['historical_trajectories']),2)
            self.assertEqual(result['history_coverage']['historical_sources_supplied'],2)
            candidate = result['candidate']
            self.assertEqual(set(candidate['training_tasks']), {'older-0', 'older-1', 'current-0', 'current-1'})
            self.assertTrue(set(first['candidate']['training_snapshots']) <= set(candidate['training_snapshots']))
            self.assertEqual(_command('node', 'status', registry)['active'], initial['active'])
            self.assertNotEqual(candidate['workflow'], current['workflow'])

            # A scored prior trace with no candidate citations is searchable.
            manifest, files = batch_files('search-')
            uncited = self.snapshot('uncited')
            uncited['collaborationEvolution'] = copy.deepcopy(current)
            uncited['events'][1]['detail'] = 'menu-reset-loop'
            old = root / 'uncited.json'
            old.write_bytes(_bytes(uncited))
            manifest['tasks'].append({'id':'uncited','split':'train','domain':'0'})

            class SearchClient(FixtureClient):
                def complete(self, purpose, payload):
                    if not self.inputs:
                        self.inputs.append(json.loads(payload['messages'][1]['content']))
                        return json.dumps({'history_query':['menu-reset-loop']})
                    return super().complete(purpose, payload)

            search = SearchClient(graph=True)
            result = learn_batch(config, manifest, files, root / 'search', search, history_files=[old])
            self.assertEqual(result['status'], 'candidate_recorded')
            self.assertEqual(len(search.inputs),2)
            self.assertEqual(search.inputs[1]['retrieved_history_sha256'],[_hash(_bytes(uncited))])
            self.assertIn('uncited',result['candidate']['training_tasks'])

    def test_second_rejection_records_failed_status_and_exact_error(self):
        manifest, sources = self.batch()
        tmp_root = Path(__file__).resolve().parents[1] / '.test-tmp'
        tmp_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=tmp_root) as tmp:
            root = Path(tmp)
            filenames = []
            for i, source in enumerate(sources):
                path = root / f'source-{i}.json'
                path.write_bytes(_bytes(source['snapshot']))
                filenames.append(path)

            class Client:
                testing = True
                def __init__(self): self.calls = 0
                def complete(self, purpose, payload):
                    self.calls += 1
                    return 'invalid JSON'

            client = Client()
            config = {'batch_registry': str(root / 'registry'), 'role_model': 'offline', 'max_output_tokens': 1000}
            def command(node, operation, *args):
                if operation == 'runtime-config':
                    return {'config': sources[0]['snapshot']['collaborationEvolution']}
                self.assertEqual(operation, 'ingest')
                return {}

            with patch('python.batch_learning._command', side_effect=command):
                with self.assertRaises(ValueError):
                    learn_batch(config, manifest, filenames, root / 'attempt', client)
            self.assertEqual(client.calls, 2)
            status = json.loads((root / 'attempt/status.json').read_text(encoding='utf-8'))
            self.assertEqual(status['status'], 'failed')
            self.assertIn('Error', status['error_type'])
            self.assertTrue(status['error'])
            self.assertEqual(status['source_sha256'], sources[0]['snapshot_sha256'])
            request = json.loads((root / 'attempt/request-0.json').read_text(encoding='utf-8'))
            self.assertIn('does not prove any retry occurred', request['messages'][0]['content'])

    def test_cli_rejection_preserves_diagnostics_in_repair_and_failed_status(self):
        manifest, sources = self.batch()
        tmp_root = Path(__file__).resolve().parents[1] / '.test-tmp'
        tmp_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=tmp_root) as tmp:
            root = Path(tmp)
            files = []
            for index, source in enumerate(sources):
                path = root / f'{index}.json'
                path.write_bytes(_bytes(source['snapshot']))
                files.append(path)
            detail = 'outcome lacks accepted matching Monitor feedback: ' + 'source diagnostic; ' * 200
            class Client:
                testing = True
                def complete(self, purpose, payload):
                    return json.dumps({'experiences': [{}], 'retire_ids': [], 'reason': 'offline gate test',
                        'workflow_decision':{'action':'no_change','reason':'Existing graph handles the observation'}})
            def command(node, operation, *args):
                if operation == 'runtime-config':
                    return {'config': sources[0]['snapshot']['collaborationEvolution']}
                if operation == 'propose':
                    raise subprocess.CalledProcessError(1, 'node propose', stderr=detail)
                return {}
            config = {'batch_registry': str(root / 'registry'), 'role_model': 'offline', 'max_output_tokens': 1000}
            with patch('python.batch_learning._command', side_effect=command):
                with self.assertRaises(subprocess.CalledProcessError):
                    learn_batch(config, manifest, files, root / 'attempt', Client())
            status = json.loads((root / 'attempt/status.json').read_text(encoding='utf-8'))
            self.assertEqual(status['status'], 'failed')
            self.assertEqual(status['error_type'], 'CalledProcessError')
            self.assertEqual(status['error'], detail)
            repair = json.loads((root / 'attempt/request-1.json').read_text(encoding='utf-8'))
            self.assertIn(detail, repair['messages'][0]['content'])


if __name__ == '__main__':
    unittest.main()
