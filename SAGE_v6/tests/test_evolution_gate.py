"""Selection gates guard against tiny wins, protocol collapse and incomplete costs."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from sage6.evolution import Trial, assess
from sage6.workflow import Workflow, default_workflow


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.parent=default_workflow()
        spec=self.parent.to_dict()
        spec['strategies']['planner']={'horizon':'next_checkpoint'}
        self.child=Workflow(spec)

    def review(self, before, after, old_tokens=100, new_tokens=100, failure=None):
        a=[Trial(str(i),'validation',self.parent.identity,'conditions',score,old_tokens,1,'action_limit')
           for i,score in enumerate(before)]
        b=[Trial(str(i),'validation',self.child.identity,'conditions',score,new_tokens,1,'action_limit')
           for i,score in enumerate(after)]
        if failure:
            b[0]=replace(b[0],episode_status=failure)
        return assess(self.parent,self.child,a,b)

    def test_single_success_and_small_token_saving_do_not_promote(self):
        self.assertFalse(self.review([0,0],[1,0])['approved'])
        self.assertFalse(self.review([1],[1],new_tokens=99)['approved'])
        self.assertTrue(self.review([1],[1],new_tokens=90)['approved'])

    def test_quality_gain_cost_boundary_and_no_score_regression(self):
        self.assertTrue(self.review([0,0],[1,1],new_tokens=115)['approved'])
        self.assertFalse(self.review([0,0],[1,1],new_tokens=116)['approved'])
        self.assertFalse(self.review([1],[0],new_tokens=1)['approved'])
        self.assertFalse(self.review([0.8],[0.5],new_tokens=1)['approved'])
        self.assertFalse(self.review([1],[1],old_tokens=0,new_tokens=0)['approved'])

    def test_complete_official_scores_survive_protocol_warning(self):
        review=self.review([0,0,0],[0,1,1],new_tokens=50,failure='protocol_error')
        self.assertTrue(review['approved'])
        self.assertEqual(review['candidate_protocol_failures'],['0'])
        self.assertEqual(review['full_successes'],[0,2])
        self.assertFalse(review['production_ready'])
        self.assertTrue(review['requires_confirmation'])
        review=self.review([0,0,0],[0,1,1],new_tokens=50,failure='local_limit')
        self.assertFalse(review['approved'])
        self.assertEqual(review['candidate_policy_failures'],['0'])

    def write_trial(self, root, *, status='action_limit', unknown=0, missing_reply=False):
        result=dict(run_id='run',task_id='task',split='validation',graph=self.parent.to_dict(),
                    graph_id=self.parent.identity,comparison_key='conditions',status=status,
                    calls=1,project_tokens=5,unknown_usage=unknown)
        grade=dict(run_id='run',task_id='task',status='graded',score=0,cleaned=True,
                   cleanup_errors=[],project_tokens=5,episode_status=status)
        events=[dict(event='policy_node',policy_id=self.parent.identity,active=True),
                dict(event='request',number=1,role='solver')]
        if not missing_reply:
            events.append(dict(event='reply',number=1,role='solver',input_tokens=2,output_tokens=3))
        (root/'result.json').write_text(json.dumps(result),encoding='utf8')
        (root/'grade.json').write_text(json.dumps(grade),encoding='utf8')
        (root/'events.jsonl').write_text('\n'.join(json.dumps(e) for e in events),encoding='utf8')

    def test_recorded_trial_rejects_engineering_errors_and_unknown_charges(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for status in ('model_error','execution_error','setup_error','unknown'):
                self.write_trial(root,status=status)
                with self.subTest(status=status),self.assertRaisesRegex(ValueError,'completed method'):
                    Trial.from_run(root)
            self.write_trial(root,unknown=1)
            with self.assertRaisesRegex(ValueError,'known provider usage'):
                Trial.from_run(root)
            self.write_trial(root,missing_reply=True)
            with self.assertRaisesRegex(ValueError,'complete matching provider usage'):
                Trial.from_run(root)
            self.write_trial(root)
            self.assertEqual(Trial.from_run(root).episode_status,'action_limit')
            result=json.loads((root/'result.json').read_text())
            result['calls']=2
            (root/'result.json').write_text(json.dumps(result),encoding='utf8')
            with self.assertRaisesRegex(ValueError,'call count mismatch'):
                Trial.from_run(root)

    def test_recorded_protocol_failure_is_auditable_but_cannot_be_selected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.write_trial(root,status='local_limit')
            self.assertEqual(Trial.from_run(root).episode_status,'local_limit')
