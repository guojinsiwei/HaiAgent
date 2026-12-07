"""Selection must not reward protocol failures, incomplete accounting or noise."""
import json
import tempfile
import unittest
from pathlib import Path

from sage5.evolution import Trial, assess
from sage5.workflow import Workflow, default_workflow


class EvolutionGateTests(unittest.TestCase):
    def setUp(self):
        self.parent = default_workflow()
        spec = self.parent.to_dict()
        spec['strategies']['planner'] = {'horizon': 'next_checkpoint'}
        self.child = Workflow(spec)

    def review(self, baseline_scores, candidate_scores, baseline_tokens=100,
               candidate_tokens=100, candidate_status='verified'):
        baseline = [Trial(str(i), 'validation', self.parent.identity, str(i), score,
                          baseline_tokens, 1, 'verified') for i, score in enumerate(baseline_scores)]
        candidate = [Trial(str(i), 'validation', self.child.identity, str(i), score,
                           candidate_tokens, 1, candidate_status) for i, score in enumerate(candidate_scores)]
        return assess(self.parent, self.child, baseline, candidate)

    def test_quality_requires_two_net_successes_and_bounded_tokens(self):
        self.assertFalse(self.review([0, 0], [1, 0])['approved'])
        self.assertTrue(self.review([0, 0], [1, 1], candidate_tokens=115)['approved'])
        self.assertFalse(self.review([0, 0], [1, 1], candidate_tokens=116)['approved'])

    def test_efficiency_requires_ten_percent_and_preserves_both_score_measures(self):
        self.assertFalse(self.review([1, 1], [1, 1], candidate_tokens=91)['approved'])
        self.assertTrue(self.review([1, 1], [1, 1], candidate_tokens=90)['approved'])
        self.assertFalse(self.review([1, 0], [0.5, 0.5], candidate_tokens=50)['approved'])
        self.assertFalse(self.review([1, 0.8], [1, 0.5], candidate_tokens=50)['approved'])
        self.assertFalse(self.review([1], [1], baseline_tokens=0, candidate_tokens=0)['approved'])

    def test_complete_official_scores_survive_protocol_warning(self):
        review = self.review([0, 0], [1, 1], candidate_tokens=50, candidate_status='protocol_error')
        self.assertTrue(review['approved'])
        self.assertEqual(review['candidate_protocol_failures'], ['0', '1'])
        self.assertFalse(review['production_ready'])
        self.assertTrue(review['requires_confirmation'])
        review = self.review([0, 0], [1, 1], candidate_tokens=50, candidate_status='local_limit')
        self.assertFalse(review['approved'])
        self.assertEqual(review['candidate_policy_failures'], ['0', '1'])

    def save_run(self, root, *, status='verified', unknown_usage=0, reply=True):
        result = dict(run_id='run', task_id='t', split='validation', graph=self.parent.to_dict(),
                      graph_id=self.parent.identity, comparison_key='same', status=status,
                      project_tokens=100, calls=1, unknown_usage=unknown_usage, repair_unknown_usage=0)
        grade = dict(run_id='run', task_id='t', status='graded', cleaned=True,
                     episode_status=status, project_tokens=100, score=1)
        events = [dict(event='policy_node', active=True, policy_id=self.parent.identity),
                  dict(event='request', number=1, role='solver')]
        if reply:
            events.append(dict(event='reply', number=1, role='solver', input_tokens=90, output_tokens=10))
        (root/'result.json').write_text(json.dumps(result), encoding='utf8')
        (root/'grade.json').write_text(json.dumps(grade), encoding='utf8')
        (root/'events.jsonl').write_text('\n'.join(json.dumps(e) for e in events), encoding='utf8')

    def test_official_grade_cannot_mask_engineering_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for status in ('model_error', 'execution_error', 'setup_error', 'cleanup_error', 'unknown'):
                self.save_run(root, status=status)
                with self.subTest(status=status), self.assertRaisesRegex(ValueError, 'non-engineering'):
                    Trial.from_run(root)
            self.save_run(root, status='protocol_error')
            self.assertEqual(Trial.from_run(root).episode_status, 'protocol_error')

    def test_reported_known_tokens_need_complete_request_ledger(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.save_run(root)
            self.assertEqual(Trial.from_run(root).tokens, 100)
            self.save_run(root, unknown_usage=1)
            with self.assertRaisesRegex(ValueError, 'unknown usage'):
                Trial.from_run(root)
            self.save_run(root, reply=False)
            with self.assertRaisesRegex(ValueError, 'reconciled'):
                Trial.from_run(root)
            self.save_run(root)
            result = json.loads((root/'result.json').read_text())
            result['calls'] = 2
            (root/'result.json').write_text(json.dumps(result), encoding='utf8')
            with self.assertRaisesRegex(ValueError, 'call counts'):
                Trial.from_run(root)

    def test_packaged_default_matches_runtime_schema(self):
        path = Path(__file__).resolve().parents[1]/'default-workflow.json'
        self.assertEqual(Workflow.load(path).identity, self.parent.identity)


if __name__ == '__main__':
    unittest.main()
