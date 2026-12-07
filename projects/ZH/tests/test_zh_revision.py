"""Compatibility, grounded repair and progressive trial regression checks."""
from copy import deepcopy
import json
import unittest
import test_zh_learning
from test_additive_learning import configuration, trajectory, workflow_proposal, Evaluator


class RevisionTests(unittest.TestCase):
    setUp = test_zh_learning.ZHLearningTests.setUp
    setup = test_zh_learning.ZHLearningTests.setup
    def test_received_record_shape_converts_and_changes_real_path(self):
        reply = workflow_proposal()
        reply['record'] = reply.pop('collaboration_experiences')[0]
        reply['record'].pop('avoid_when')
        reply['record']['lesson'] = [reply['record']['lesson']]
        reply['record']['sources'] = dict(task_id='train', steps=['0', '1'])
        reply['graph'].pop('max_visits')
        reply['graph']['description'] = 'review on stalled steps'
        registry, learner, client = self.setup([reply])
        result = learner.learn([trajectory()])['lanes']['workflow']
        self.assertEqual(result['status'], 'proposed')
        self.assertEqual(len(client.calls), 1)
        self.assertTrue(any(x['event'] == 'proposal_normalized' for x in registry.history()))
        candidate = registry.candidates()[0]
        self.assertEqual(candidate['new_experiences'][0]['sources'][0]['steps'], [0, 1])
        self.assertNotEqual(candidate['version']['graph'], registry.current()['graph'])

    def test_conflicting_alias_never_silently_overrides_evidence(self):
        bad = workflow_proposal()
        bad['record'] = deepcopy(bad['collaboration_experiences'][0])
        bad['record']['sources'][0]['steps'] = [99]
        registry, learner, client = self.setup([bad] * 5)
        result = learner.learn([trajectory()])['lanes']['workflow']
        self.assertEqual(result['status'], 'repair_pending')
        self.assertIn('conflicting', result['error'])
        self.assertEqual(registry.candidates(), [])

    def test_evidence_still_checked_after_alias_conversion(self):
        bad = workflow_proposal()
        bad['records'] = bad.pop('collaboration_experiences')
        bad['records'][0]['sources'][0]['steps'] = ['900']
        registry, learner, client = self.setup([bad] * 5)
        self.assertEqual(learner.learn([trajectory()])['lanes']['workflow']['status'], 'repair_pending')
        self.assertEqual(registry.candidates(), [])

    def test_regression_feedback_is_delivered_to_next_revision(self):
        registry, learner, client = self.setup([workflow_proposal(), workflow_proposal()])
        old = registry.current()
        cid = learner.learn([trajectory()])['lanes']['workflow']['candidate_id']
        learner.evaluate(cid, Evaluator(lambda t,v:(1 if v == old else 0, 1)))
        learner.learn([trajectory('new')])
        repair = json.loads(client.calls[-1][1][-1]['content'])
        self.assertIn('quality_regression_revise', repair['saved_proposal']['error'])
        self.assertEqual(registry.current(), old)

    def test_completed_engineering_pair_moves_in_order_without_replay(self):
        cfg = configuration(False, True)
        cfg['validation_tasks'].append(dict(task_id='dev2', split='development'))
        registry, learner, _ = self.setup([workflow_proposal()], config=cfg)
        cid = learner.learn([trajectory()])['lanes']['workflow']['candidate_id']
        class BoundFailure:
            live = False
            def __init__(self):self.calls = []
            def __call__(self, t, v):
                self.calls.append(t['task_id'])
                if t['task_id'] == 'dev':
                    return dict(task_id=t['task_id'], version_id=v['version_id'], completed=False,
                                engineering_error=True, actual_requests=1, actions=1, cost=.2)
                return dict(task_id=t['task_id'], version_id=v['version_id'], completed=True,
                            engineering_error=False, score=0, cost=.2)
        evaluator = BoundFailure()
        self.assertEqual(learner.evaluate(cid, evaluator)['status'], 'inconclusive')
        self.assertEqual(learner.pending_evaluations(), [cid])
        result = learner.evaluate(cid, evaluator)
        self.assertEqual(result['status'], 'published')
        self.assertEqual(evaluator.calls, ['dev', 'dev2', 'dev2'])
        self.assertEqual(len(result['prior_attempts']), 1)

    def test_resumed_repair_rebinds_to_current_parent(self):
        bad = dict(decision='propose', records=[])
        registry, learner, client = self.setup([bad]*5 + [workflow_proposal()])
        learner.learn([trajectory()])
        pending = registry._read()['repair_queue']['workflow']
        # An independent task-lane publication occurs before the next checkpoint.
        from additive.evolution import _version
        with registry._locked():
            state = registry._read();parent = registry.current()
            changed = _version(parent['graph'], [], [], ['additional-source'])
            state['versions'][changed['version_id']] = changed
            state['active_version_id'] = changed['version_id'];registry._write(state)
        result = learner.learn([trajectory('new')])['lanes']['workflow']
        self.assertEqual(registry.candidates()[0]['parent_version_id'], changed['version_id'])
        self.assertNotEqual(pending['parent_version_id'], changed['version_id'])
        self.assertEqual(result['status'], 'proposed')


if __name__ == '__main__':unittest.main()
