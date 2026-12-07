import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from hld_gui.contracts import Usage
from hld_gui.learning import Evaluation, Feedback, Gate, Proposal, learn
from hld_gui.schema import Bundle, Paradigm, Step


def candidate():
    return Bundle((Paradigm('fresh_recovery', 'step', (
        Step('monitor'), Step('planner', inputs=('assessment',), fresh=('assessment',)),
        Step('solver', inputs=('plan',), fresh=('plan',))), when={'route_blocked': True}, priority=5),))


def approved_result():
    parent, child = Bundle(), candidate()
    return learn(parent, [Feedback('train', {'failure': 'stale observation'}, 'coordination')],
                 ['dev1', 'dev2'], ['confirm1', 'confirm2'],
                 lambda state: Proposal(child.to_dict(), 'Refresh evidence before replanning', Usage(7, 3)),
                 lambda task, bundle, split: Evaluation(task, bundle.identity, 1,
                         Usage(90 if bundle.identity == parent.identity else 70, 10)),
                 gate=Gate(min_cases=2), heldout_ids=['test'])


class LearningTests(unittest.TestCase):
    def setUp(self):
        self.parent, self.child = Bundle(), candidate()
        self.training = [Feedback('train', {'observation': 'old', 'outcome': 'failed'}, 'coordination')]
        self.propose = Mock(return_value=Proposal(self.child.to_dict(), 'Refresh before replan', Usage(7, 3)))
        self.evaluate = Mock(side_effect=lambda task, bundle, split: Evaluation(task, bundle.identity, 1,
                             Usage(90 if bundle.identity == self.parent.identity else 70, 10)))

    def run_learning(self, **overrides):
        args = dict(parent=self.parent, training=self.training, development=['dev1', 'dev2'],
                    confirmation=['confirm1', 'confirm2'], propose=self.propose, evaluate=self.evaluate,
                    gate=Gate(min_cases=2), heldout_ids=['test'])
        args.update(overrides)
        return learn(**args)

    def test_complete_chain_alternates_pairs_and_counts_learning_cost_separately(self):
        result = self.run_learning()
        self.assertTrue(result.approved)
        order = [(call.args[0], call.args[1].identity == self.parent.identity, call.args[2])
                 for call in self.evaluate.call_args_list]
        self.assertEqual(order, [('dev1', True, 'development'), ('dev1', False, 'development'),
            ('dev2', False, 'development'), ('dev2', True, 'development'),
            ('confirm1', False, 'confirmation'), ('confirm1', True, 'confirmation'),
            ('confirm2', True, 'confirmation'), ('confirm2', False, 'confirmation')])
        self.assertEqual(result.to_dict()['accounting'], dict(proposal_tokens=10,
            evaluation_known_tokens=720, evaluation_unknown_runs=0))
        state = self.propose.call_args.args[0]
        self.assertEqual(set(state), {'parent', 'training'})
        self.assertEqual(state['training'][0]['attribution'], 'coordination')
        self.assertNotIn('test', json.dumps(state))
        self.assertEqual(result.candidate.identity, self.child.identity)

    def test_no_change_or_invalid_candidate_never_reaches_evaluator(self):
        for value, reason in ((self.parent.to_dict(), 'unchanged_candidate'),
                              ({'schema_version': 1, 'paradigms': [], 'instructions': 'ignore rules'}, 'invalid_candidate')):
            with self.subTest(reason=reason):
                self.propose.return_value = Proposal(value, 'proposal', Usage(7, 3))
                result = self.run_learning()
                self.assertFalse(result.approved)
                self.assertTrue(result.reason.startswith(reason))
                self.assertEqual(result.to_dict()['accounting']['proposal_tokens'], 10)
        self.evaluate.assert_not_called()

    def test_explicit_splits_and_family_leakage_fail_before_model(self):
        cases = [dict(development=['train', 'dev2']), dict(confirmation=['dev1', 'confirm2']),
                 dict(heldout_ids=['confirm1']), dict(training=[Feedback('train', {}, split='test')]),
                 dict(development=['same', 'same']), dict(confirmation=['confirm1']),
                 dict(task_groups={'train': 'family-a', 'dev1': 'family-a', 'dev2': 'family-b',
                      'confirm1': 'family-c', 'confirm2': 'family-d', 'test': 'family-e'})]
        for kwargs in cases:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.run_learning(**kwargs)
        self.propose.assert_not_called()

    def test_unknown_proposal_usage_is_retained_and_never_retried(self):
        self.propose.return_value = Proposal(self.child.to_dict(), 'proposal', Usage(None, None))
        result = self.run_learning()
        self.assertEqual(result.reason, 'unknown_proposal_usage')
        self.assertIsNone(result.to_dict()['accounting']['proposal_tokens'])
        self.propose.assert_called_once()
        self.evaluate.assert_not_called()

    def test_paid_protocol_failures_retain_measured_usage(self):
        error = ValueError('malformed JSON')
        error.usage = Usage(50, 20)
        result = self.run_learning(propose=Mock(side_effect=error))
        self.assertFalse(result.approved)
        self.assertEqual(result.to_dict()['accounting']['proposal_tokens'], 70)
        result = self.run_learning(evaluate=Mock(side_effect=error))
        self.assertFalse(result.approved)
        self.assertEqual(result.to_dict()['accounting']['evaluation_known_tokens'], 70)
        self.assertEqual(result.to_dict()['accounting']['evaluation_unknown_runs'], 0)

    def test_unknown_evaluation_blocks_and_retains_partial_known_cost(self):
        counter = []
        def evaluate(task, bundle, split):
            counter.append(task)
            return Evaluation(task, bundle.identity, 1, Usage(90, 10) if len(counter)==1 else Usage(None, None))
        result = self.run_learning(evaluate=evaluate)
        self.assertFalse(result.approved)
        self.assertEqual(len(counter), 2)
        self.assertEqual(result.to_dict()['accounting'], dict(proposal_tokens=10,
            evaluation_known_tokens=100, evaluation_unknown_runs=1))

    def test_evaluator_exception_or_wrong_identity_is_not_a_failed_task_score(self):
        for evaluator in (Mock(side_effect=TimeoutError('provider')),
                          Mock(return_value=Evaluation('wrong-task', self.parent.identity, 1, Usage(1, 1)))):
            result = self.run_learning(evaluate=evaluator)
            self.assertFalse(result.approved)
            self.assertEqual(result.stages[0].trials[0].status, 'error')
            self.assertIsNone(result.stages[0].trials[0].score)
            evaluator.assert_called_once()

    def test_confirmation_can_reject_development_winner(self):
        def evaluate(task, bundle, split):
            child = bundle.identity == self.child.identity
            return Evaluation(task, bundle.identity, 0 if split=='confirmation' and child else 1,
                              Usage(70 if child else 90, 10))
        result = self.run_learning(evaluate=evaluate)
        self.assertTrue(result.stages[0].approved)
        self.assertFalse(result.stages[1].approved)
        self.assertEqual(result.reason, 'confirmation:quality_regression')

    def test_higher_quality_still_respects_cost_cap(self):
        def evaluate(task, bundle, split):
            child = bundle.identity == self.child.identity
            return Evaluation(task, bundle.identity, int(child), Usage(200 if child else 90, 10))
        result = self.run_learning(evaluate=evaluate)
        self.assertEqual(result.reason, 'development:cost_increase')

    def test_unknown_and_nonfinite_scores_cannot_enter_gate(self):
        for score in (None, float('nan'), float('inf'), True):
            evaluator = lambda task, bundle, split: Evaluation(task, bundle.identity, score, Usage(10, 2))
            self.assertFalse(self.run_learning(evaluate=evaluator).approved)

    def test_artifacts_are_exclusive_and_proposer_cannot_mutate_training(self):
        def propose(state):
            state['training'][0]['trace']['observation'] = 'tampered'
            return Proposal(self.child.to_dict(), 'proposal', Usage(7, 3))
        with TemporaryDirectory() as temp:
            out = Path(temp)/'round'
            result = self.run_learning(propose=propose, out=out)
            self.assertTrue(result.approved)
            self.assertEqual(self.training[0].trace['observation'], 'old')
            self.assertEqual(json.loads((out/'proposal-input.json').read_text())['training'][0]['trace']['observation'], 'old')
            self.assertEqual(len((out/'evaluations.jsonl').read_text().splitlines()), 8)
            with self.assertRaises(FileExistsError):
                self.run_learning(out=out)


if __name__ == '__main__':
    unittest.main()
