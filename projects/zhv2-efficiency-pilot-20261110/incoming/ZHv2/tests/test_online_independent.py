"""Online two-lane orchestration; mocked model/GUI, real pending selection."""
import copy
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
TEMP = ROOT / '.test-tmp'
TEMP.mkdir(exist_ok=True)
sys.path[:0] = [str(ROOT / 'yz_source'), str(ROOT / 'ablation/online')]
import run as online


class OnlineIndependentTests(unittest.TestCase):
    def fixture(self, root, arm='full'):
        parent = {'id': 'parent', 'parent': None, 'experiences': [], 'workflow': {'id': 'graph0'}}
        task = {**copy.deepcopy(parent), 'id': 'task1', 'parent': 'parent',
                'experiences': [{'id': 't1', 'kind': 'task', 'lesson': 'Task-only lesson'}]}
        workflow = {**copy.deepcopy(parent), 'id': 'workflow1', 'parent': 'parent',
                    'experiences': [{'id': 'c1', 'kind': 'collaboration', 'lesson': 'Workflow-only lesson'}],
                    'workflow': {'id': 'graph1'}}
        state = {'active': 'parent', 'versions': {'parent': parent, 'task1': task, 'workflow1': workflow},
                 'reports': {}, 'history': []}
        learned = {'status': 'lanes_completed', 'lanes': {
            'task': {'status': 'candidate_recorded', 'candidate': copy.deepcopy(task)},
            'workflow': {'status': 'candidate_recorded', 'candidate': copy.deepcopy(workflow)}}}
        events = []
        online.save(root / 'arms' / arm / 'initial.json', {'config': parent})

        def current():
            return {'registry_version_id': state['active'],
                    'config': copy.deepcopy(state['versions'][state['active']])}

        def cli(plan, operation, *args):
            if operation == 'status':
                return copy.deepcopy(state)
            if operation == 'runtime-config':
                return current()
            if operation == 'rebase':
                candidate_id = args[args.index('--candidate') + 1]
                lane = args[args.index('--lane') + 1]
                events.append(('rebase', lane, candidate_id, state['active']))
                self.assertEqual((lane, candidate_id, state['active']), ('workflow', 'workflow1', 'task1'))
                rebased = copy.deepcopy(state['versions'][candidate_id])
                rebased.update(id='workflow-rebased', parent=state['active'])
                rebased['experiences'] = copy.deepcopy(state['versions']['task1']['experiences']) + rebased['experiences']
                state['versions'][rebased['id']] = rebased
                return copy.deepcopy(rebased)
            self.fail('unexpected native CLI operation ' + operation)

        return state, learned, current, cli, events

    def invoke(self, root, state, learned, current, cli, events, *, arm='full',
               publish_task=False, task_failure=False, stop_on_task=False):
        starting = current()

        def learn(*args, **kwargs):
            events.append(('learn', state['active']))
            kwargs['check_stop']()
            return copy.deepcopy(learned)

        def prepare(root, plan, selected_arm, checkpoint, pinned, candidate, work, manifest):
            events.append(('prepare', work.name, candidate['id'], pinned['registry_version_id']))
            self.assertEqual(state['active'], pinned['registry_version_id'])
            self.assertEqual(candidate['parent'], pinned['registry_version_id'])
            self.assertEqual(work.parent.name, 'evaluations')
            if candidate['id'] == 'workflow-rebased':
                self.assertIn('t1', [x['id'] for x in candidate['experiences']])
            return {'schema_version': 1}

        def evaluate(command, **kwargs):
            work = Path(command[2]).parent
            candidate_id = command[3]
            events.append(('evaluate', work.name, candidate_id))
            if work.name == 'task' and stop_on_task:
                (root / 'USER-STOP.json').write_text('{}')
                raise subprocess.CalledProcessError(1, command)
            if work.name == 'task' and task_failure:
                raise subprocess.CalledProcessError(1, command, stderr='Synthetic isolated evaluator failure')
            status = 'promoted' if work.name == 'task' and publish_task else 'rejected'
            if status == 'promoted':
                state['active'] = candidate_id
                state['history'].append({'action': 'promote', 'to': candidate_id})
            online.save(work / 'evaluation-result.json', {'status': status, 'candidate_id': candidate_id})
            return types.SimpleNamespace(returncode=0)

        runtime = types.SimpleNamespace(MeteredClient=Mock())
        with patch.object(online, 'base_config', return_value={}), \
             patch.dict(sys.modules, {'python.runtime': runtime}), \
             patch('python.batch_learning.learn_batch_lanes', side_effect=learn), \
             patch.object(online, 'cli', side_effect=cli), \
             patch.object(online, 'prepare_suite', side_effect=prepare), \
             patch.object(online, 'env_settings', return_value={}), \
             patch.object(online.subprocess, 'run', side_effect=evaluate):
            return online.evolve(root, {'node': 'node', 'python': 'python'}, {}, arm,
                                 {'after_episode': 8}, starting, [])

    def test_both_lanes_get_independent_validation_slots_and_artifacts(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as directory:
            root = Path(directory)
            values = self.fixture(root)
            state, learned, current, cli, events = values
            report = self.invoke(root, *values)
            self.assertEqual(events[0], ('learn', 'parent'))
            self.assertEqual([r[1] for r in events if r[0] == 'evaluate'], ['task', 'workflow'])
            self.assertEqual(report['evaluation']['lane_statuses'], {'task': 'rejected', 'workflow': 'rejected'})
            self.assertTrue(report['independent_learning'])
            for lane in ('task', 'workflow'):
                self.assertTrue((root / 'arms/full/updates/8/evaluations' / lane / 'lane-result.json').exists())
            self.assertEqual(online.read(root / 'arms/full/updates/8/summary.json'), report)

    def test_task_learning_failure_does_not_skip_workflow_validation(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as directory:
            root = Path(directory)
            values = self.fixture(root)
            values[1]['lanes']['task'] = {'status': 'failed', 'error': 'Synthetic task learning failure'}
            report = self.invoke(root, *values)
            self.assertEqual([r[1] for r in values[4] if r[0] == 'evaluate'], ['workflow'])
            self.assertEqual(report['evaluations']['task']['evaluation']['status'], 'no_eligible_candidate')
            self.assertEqual(report['evaluations']['workflow']['evaluation']['status'], 'rejected')

    def test_unchanged_active_baseline_is_not_misclassified_as_evaluation_failure(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as directory:
            root = Path(directory)
            values = self.fixture(root)
            values[1]['lanes']['task'] = {'status': 'candidate_recorded',
                'candidate': {**copy.deepcopy(values[0]['versions']['parent']), 'unchanged': True}}
            values[1]['lanes']['workflow'] = {'status': 'disabled'}
            report = self.invoke(root, *values)
            self.assertEqual([r for r in values[4] if r[0] in ('prepare', 'evaluate', 'rebase')], [])
            self.assertEqual(report['evaluations']['task']['evaluation']['status'],
                             'hypotheses_only_no_runtime_change')
            self.assertFalse(report['published'])

    def test_task_evaluator_failure_does_not_skip_workflow_validation(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as directory:
            root = Path(directory)
            values = self.fixture(root)
            report = self.invoke(root, *values, task_failure=True)
            self.assertEqual([r[1] for r in values[4] if r[0] == 'evaluate'], ['task', 'workflow'])
            self.assertEqual(report['evaluations']['task']['evaluation']['status'], 'failed')
            self.assertEqual(report['evaluations']['workflow']['evaluation']['status'], 'rejected')
            self.assertFalse((root / 'ERROR-STOP.json').exists())

    def test_published_task_is_preserved_when_sibling_workflow_gets_fresh_validation(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as directory:
            root = Path(directory)
            values = self.fixture(root)
            report = self.invoke(root, *values, publish_task=True)
            events = values[4]
            rebase = events.index(('rebase', 'workflow', 'workflow1', 'task1'))
            prepare = events.index(('prepare', 'workflow', 'workflow-rebased', 'task1'))
            self.assertLess(rebase, prepare)
            self.assertIn(('evaluate', 'workflow', 'workflow-rebased'), events)
            self.assertTrue(report['evaluations']['workflow']['rebase']['requires_fresh_evaluation'])
            self.assertEqual(report['after_version'], 'task1')
            self.assertTrue(report['published'])

    def test_disabled_lane_has_no_evaluation_or_artifact_directory(self):
        for arm, disabled, active in [('without_task', 'task', 'workflow'),
                                      ('without_collaboration', 'workflow', 'task')]:
            with self.subTest(arm=arm), tempfile.TemporaryDirectory(dir=TEMP) as directory:
                root = Path(directory)
                values = self.fixture(root, arm)
                values[1]['lanes'][disabled] = {'status': 'disabled'}
                report = self.invoke(root, *values, arm=arm)
                self.assertEqual([r[1] for r in values[4] if r[0] == 'evaluate'], [active])
                self.assertEqual(report['evaluations'][disabled]['evaluation']['status'], 'disabled')
                self.assertFalse((root / 'arms' / arm / 'updates/8/evaluations' / disabled).exists())

    def test_user_stop_during_first_validation_prevents_second_lane(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as directory:
            root = Path(directory)
            values = self.fixture(root)
            with self.assertRaisesRegex(RuntimeError, 'Run stopped: USER-STOP'):
                self.invoke(root, *values, stop_on_task=True)
            self.assertEqual([r[1] for r in values[4] if r[0] == 'evaluate'], ['task'])
            self.assertTrue((root / 'USER-STOP.json').exists())
            self.assertFalse((root / 'arms/full/updates/8/summary.json').exists())


if __name__ == '__main__':
    unittest.main()
