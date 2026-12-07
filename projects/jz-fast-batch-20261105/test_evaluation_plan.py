import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from evaluation_plan import build_evaluation_plan, inspect_native_coverage


ROOT = Path(__file__).resolve().parent


class EvaluationPlanTests(unittest.TestCase):
    def setUp(self):
        self.base = {'id': 'baseline', 'experiences': [],
                     'workflow': {'hook': 'agent_main', 'nodes': ['planner', 'solver']}}
        self.candidate = {**copy.deepcopy(self.base), 'id': 'candidate', 'parent': 'baseline'}

    def add_task(self, kind='task'):
        self.candidate['experiences'].append({'id': 'lesson', 'kind': kind, 'lesson': 'Check saved setting'})

    def test_memory_only_keeps_native_main_scope_without_operation_requirement(self):
        self.add_task()
        plan = build_evaluation_plan(self.base, self.candidate)
        self.assertEqual(plan['intervention_scope'], 'main_workflow')
        self.assertTrue(plan['requires_task_experience_exposure'])
        self.assertFalse(plan['requires_paid_workflow_operation_difference'])

    def test_graph_change_preserves_actual_paid_operation_difference(self):
        self.candidate['workflow']['nodes'].insert(1, 'monitor')
        plan = build_evaluation_plan(self.base, self.candidate)
        self.assertTrue(plan['requires_paid_workflow_operation_difference'])
        self.assertEqual(plan['intervention_scope'], 'main_workflow')

    def test_collaboration_only_is_learning_material_without_runtime_change(self):
        self.add_task('collaboration')
        plan = build_evaluation_plan(self.base, self.candidate)
        self.assertEqual(plan['status'], 'no_runtime_change')
        self.assertEqual(plan['changed_collaboration_experience_ids'], ['lesson'])

    def test_source_only_change_is_not_a_runtime_change(self):
        self.add_task()
        self.base['experiences'] = copy.deepcopy(self.candidate['experiences'])
        self.candidate['experiences'][0]['sources'] = [{'task_id': 'source-two'}]
        self.assertEqual(build_evaluation_plan(self.base, self.candidate)['status'], 'no_runtime_change')

    def test_legacy_task_memory_and_removal_are_recognized(self):
        self.base['experiences'] = [{'id': 'old', 'lesson': 'Old advice'}]
        plan = build_evaluation_plan(self.base, self.candidate)
        self.assertEqual(plan['changed_task_experience_ids'], ['old'])
        self.assertTrue(plan['requires_task_experience_exposure'])

    def test_main_graph_cannot_be_removed_to_switch_to_collaboration_scope(self):
        self.candidate.pop('workflow')
        with self.assertRaisesRegex(ValueError, 'both main'):
            build_evaluation_plan(self.base, self.candidate)

    def test_policy_and_memory_changes_do_not_drop_policy_scope(self):
        self.base.pop('workflow'); self.candidate.pop('workflow')
        self.candidate['execution_policy'] = {'memory': 'current'}
        self.add_task()
        plan = build_evaluation_plan(self.base, self.candidate)
        self.assertEqual(plan['intervention_scope'], 'execution_policy')
        self.assertTrue(plan['execution_policy_changed'])
        self.assertFalse(plan['requires_task_experience_exposure'])

    def test_changed_parent_is_refused(self):
        self.candidate['parent'] = 'another'
        with self.assertRaisesRegex(ValueError, 'parent differs'):
            build_evaluation_plan(self.base, self.candidate)


class CoverageDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.base = {'id': 'baseline', 'experiences': [],
                     'workflow': {'hook': 'agent_main', 'nodes': ['planner', 'solver']}}
        self.candidate = {**copy.deepcopy(self.base), 'id': 'candidate', 'parent': 'baseline',
                          'experiences': [{'id': 'lesson', 'kind': 'task', 'lesson': 'Check saved setting'}]}
        self.plan = build_evaluation_plan(self.base, self.candidate)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.report = {'producer': 'native_frozen_controller_coverage', 'paid_calls': 0,
                       'baseline_id': 'baseline', 'candidate_id': 'candidate', 'runtime_sha256': 'runtime',
                       'covered': True, 'reason_code': 'covered', 'cases': []}

    def artifact(self, name, value):
        data = (json.dumps(value) + '\n').encode()
        (self.root / name).write_bytes(data)
        return {'path': name, 'sha256': hashlib.sha256(data).hexdigest()}

    def fixture_case(self, ids=('lesson',), observed=True, change=True, unknown=False):
        row = {'case_id': 'frozen-task-frame', 'task_id': 'heldout', 'kind': 'failure', 'status': 'covered'}
        for arm in ('baseline', 'candidate'):
            value = {'operations': [], 'result': {
                'producer': 'native_main_input_preflight', 'task_id': 'heldout', 'runtime_sha256': 'runtime',
                'model_calls': 0, 'gui_actions': 0, 'stopped_on_input_change': arm == 'candidate' and change}}
            if not unknown:
                value['retrieval_exposures'] = [{'type': 'collaboration_exposure',
                    'experience_ids': list(ids) if arm == 'candidate' else [], 'delivered': observed,
                    'role': 'monitor', 'frame_id': 'F2'}]
            row[arm] = {'preflight': {'main-preflight.json': self.artifact(arm + '.json', value)}}
        self.report['cases'] = [row]

    def inspect(self):
        file = self.root / 'coverage.json'
        file.write_text(json.dumps(self.report))
        return inspect_native_coverage(self.plan, file)

    def test_real_native_exposure_and_input_change_allow_only_next_evaluation(self):
        self.fixture_case()
        value = self.inspect()
        self.assertEqual(value['status'], 'ready_for_native_paired_evaluation')
        self.assertEqual(value['task_experience_exposure'], 'observed')
        self.assertEqual(value['quality_status'], 'unmeasured')
        self.assertFalse(value['publication_authorized'])

    def test_empty_main_context_does_not_mean_zero_retrieval(self):
        self.fixture_case(unknown=True)
        value = self.inspect()
        self.assertEqual(value['status'], 'blocked_exposure_unknown')
        self.assertEqual(value['task_experience_exposure'], 'unknown')

    def test_no_recalled_changed_experience_stops_memory_only_evaluation(self):
        self.fixture_case(ids=('unchanged-lesson',))
        self.assertEqual(self.inspect()['status'], 'blocked_no_task_experience_hit')

    def test_shadow_retrieval_does_not_count_as_delivered(self):
        self.fixture_case(observed=False)
        self.assertEqual(self.inspect()['status'], 'blocked_no_task_experience_hit')

    def test_exposure_without_native_input_change_is_insufficient(self):
        self.fixture_case(change=False)
        self.assertEqual(self.inspect()['status'], 'blocked_no_task_experience_hit')

    def test_failed_native_coverage_stays_blocked_even_with_hits(self):
        self.fixture_case()
        self.report.update(covered=False, reason_code='behavior_coverage_rejected')
        self.assertEqual(self.inspect()['status'], 'blocked_native_coverage')

    def test_modified_exposure_artifact_is_rejected(self):
        self.fixture_case()
        with (self.root / 'candidate.json').open('ab') as stream:
            stream.write(b' ')
        with self.assertRaisesRegex(ValueError, 'hash mismatch'):
            self.inspect()

    def test_wrong_candidate_report_is_rejected(self):
        self.fixture_case()
        self.report['candidate_id'] = 'other'
        with self.assertRaisesRegex(ValueError, 'different candidate'):
            self.inspect()


if __name__ == '__main__':
    unittest.main()
