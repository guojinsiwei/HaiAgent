"""Offline regression checks for experiment admission, dispatch and publication."""
from contextlib import contextmanager
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('selection_gate_under_test', HERE/'selection_gate.py')
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def plan(arm):
    train = ['train-0', 'train-1']
    development = [f'dev-{i}' for i in range(18)]
    confirmation = [f'confirm-{i}' for i in range(18)]
    test = [f'test-{i}' for i in range(66)]
    all_ids = train + development + confirmation + test
    return dict(train=train, development=development, confirmation=confirmation,
                validation=development + confirmation, test=test, training_target=2,
                tasks=[dict(id=t, task=dict(id=t)) for t in all_ids],
                rounds=[dict(train=train, validation=development)],
                initial={arm: dict(id='initial')}, task_concurrency=2,
                minimum_common_training=1, round_admission_tokens=0)


def rows(identity, scores, tokens=100):
    return [dict(task_id=f'dev-{i}', split='validation', policy_id=identity,
                 comparison_key='same-environment', score=score, tokens=tokens,
                 episode_status='done') for i, score in enumerate(scores)]


class GateTests(unittest.TestCase):
    def assess(self, old, new):
        return gate.assess('old', 'new', old, new, ['train', 'test'],
                           [f'dev-{i}' for i in range(18)], 'development')

    def test_success_margin_and_cost_cap(self):
        old = rows('old', [1]*8 + [0]*10)
        self.assertEqual(self.assess(old, rows('new', [1]*9 + [0]*9))['reason'], 'insufficient_margin')
        accepted = self.assess(old, rows('new', [1]*10 + [0]*8, 115))
        self.assertTrue(accepted['approved'])
        self.assertEqual(accepted['gained_tasks'], ['dev-8', 'dev-9'])
        self.assertEqual(self.assess(old, rows('new', [1]*10 + [0]*8, 116))['reason'], 'token_ratio_exceeded')

    def test_savings_require_preserved_quality(self):
        old = rows('old', [1]*8 + [0]*10)
        self.assertTrue(self.assess(old, rows('new', [1]*8 + [0]*10, 90))['approved'])
        self.assertEqual(self.assess(old, rows('new', [1]*7 + [0]*11, 50))['reason'], 'quality_regression')
        partial = rows('new', [1]*8 + [0]*10, 90)
        old[-1]['score'] = 0.5
        self.assertFalse(self.assess(old, partial)['approved'])

    def test_policy_and_engineering_failures_block_promotion(self):
        old = rows('old', [0]*18)
        for status, reason in [('local_limit', 'candidate_policy_failure'),
                               ('model_error', 'engineering_failure')]:
            new = rows('new', [1]*18, 10)
            new[0]['episode_status'] = status
            self.assertEqual(self.assess(old, new)['reason'], reason)

    def test_protocol_warnings_keep_official_zeros_and_costs(self):
        old=rows('old',[1]*8+[0]*10)
        new=rows('new',[1]*11+[0]*7,90)
        new[0]['episode_status']=new[-1]['episode_status']='protocol_error'
        review=self.assess(old,new)
        self.assertTrue(review['approved'])
        self.assertEqual(review['full_successes'],[8,11])
        self.assertEqual(review['tokens'],[1800,1620])
        self.assertEqual(review['protocol_failures'],[[],['dev-0','dev-17']])
        new=rows('new',[1]*7+[0]*11,10)
        new[-1]['episode_status']='protocol_error'
        self.assertEqual(self.assess(old,new)['reason'],'quality_regression')

    def test_rejects_partial_contaminated_and_mismatched_pairs(self):
        old, new = rows('old', [0]*18), rows('new', [1]*18)
        with self.assertRaises(ValueError):
            self.assess(old, new[:-1])
        with self.assertRaises(ValueError):
            gate.assess('old','new',old,new,['dev-0'],[f'dev-{i}' for i in range(18)],'development')
        new[0]['comparison_key'] = 'different'
        with self.assertRaises(ValueError):
            self.assess(old, new)

    def test_design_accepts_single_arm_and_rejects_holdout_reuse(self):
        value = plan('v5')
        gate.validate_design(value, [r['id'] for r in value['tasks']], {'v4','v5'})
        value['rounds'][0]['validation'] = value['confirmation']
        with self.assertRaises(ValueError):
            gate.validate_design(value, [r['id'] for r in value['tasks']], {'v4','v5'})

    def test_dispatch_stops_and_drains_after_first_failure(self):
        started, progress = [], []
        release = threading.Event()
        def execute(job):
            started.append(job['out'])
            if job['out'] == '0':
                raise RuntimeError('unknown model usage')
            release.wait(2)
            return job['out']
        def record(state):
            progress.append(state)
            if state['halted']:
                release.set()
        valid, errors = gate.bounded_batch([dict(out=str(i)) for i in range(5)], 2, execute, record)
        self.assertEqual(set(started), {'0','1'})
        self.assertEqual(valid, {'1':'1'})
        self.assertEqual(errors['2'], 'not_started_after_engineering_failure')
        self.assertFalse(progress[-1]['in_flight'])
        self.assertTrue(progress[-1]['halted'])


class Policy:
    def __init__(self, value):
        self.value = value
        self.identity = value['id']
    def to_dict(self):
        return self.value


@contextmanager
def campaign_fixture():
    arm = 'v5' if (HERE/'matched_learning.py').exists() else 'v6'
    filename = 'campaign.py' if arm == 'v6' else 'matched_learning.py'
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        def write(path, value):
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text(json.dumps(value), encoding='utf-8')
        value = plan(arm)
        write(root/('learning-plan.json' if arm == 'v6' else 'matched-plan.json'), value)
        write(root/'budget-state.json', dict(spent=0, reserved=0))
        write(root/'plan.json', dict(max_total_tokens=10000000))
        runner = types.SimpleNamespace(ROOT=root, BASE=root, write=write, configure=lambda:None,
                                      check_stop=lambda:None, budget_limits_disabled=lambda:True)
        lock = types.SimpleNamespace(LOCK_EX=1, LOCK_NB=2, flock=lambda *args:None)
        with patch.dict(sys.modules, {'runner':runner, 'regression':runner,
                                     'fcntl':lock, 'selection_gate':gate}):
            spec = importlib.util.spec_from_file_location('campaign_under_test', HERE/filename)
            campaign = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(campaign)
            campaign.policy = lambda arm, value: Policy(value)
            campaign.validate_plan = lambda: gate.validate_design(value,
                [r['id'] for r in value['tasks']], {arm})
            campaign.coverage = lambda: {arm: dict(valid=2, planned=2)}
            yield campaign, arm, root


class CampaignTests(unittest.TestCase):
    def test_confirmation_accepts_once_and_incomplete_confirmation_cannot_publish(self):
        for fails in (False, True):
            with self.subTest(fails=fails), campaign_fixture() as (campaign, arm, root):
                def execute(job):
                    if fails:
                        raise ValueError('unknown request usage')
                    identity = job['workflow']['id']
                    return dict(task_id=job['task']['id'],split='validation',policy_id=identity,
                                comparison_key='same',score=int(identity=='candidate'),tokens=100,
                                episode_status='done')
                campaign.episode = execute
                published = campaign.confirm({arm:Policy(dict(id='candidate'))})
                if fails:
                    self.assertIsNone(published)
                    self.assertEqual(campaign.read(root/'status.json')['phase'], 'confirmation')
                    self.assertFalse((root/'confirmation/review.json').exists())
                    self.assertFalse((root/'frozen-policies.json').exists())
                else:
                    self.assertEqual(published[arm].identity, 'candidate')
                    self.assertTrue(campaign.read(root/'confirmation/review.json')['arms'][arm]['approved'])

    def test_unknown_proposal_is_held_but_known_invalid_candidate_is_rejected(self):
        with campaign_fixture() as (campaign, arm, root):
            result = campaign.proposal_failure(arm, 0, ValueError('missing reply'))
            self.assertEqual(result['reason'], 'proposal_engineering_failure')
            campaign.save(root/'search'/arm/'round-00/proposal-reply.json',
                          dict(input_tokens=100,output_tokens=50))
            result = campaign.proposal_failure(arm, 0, ValueError('invalid schema'))
            self.assertEqual(result['reason'], 'invalid_candidate')

    def test_graded_model_failure_and_unknown_usage_are_never_valid_trials(self):
        for extras in (dict(status='model_error'), dict(status='done',unknown_usage=1)):
            with self.subTest(extras=extras), campaign_fixture() as (campaign, arm, root):
                campaign.save(root/'attempt/result.json', extras)
                campaign.save(root/'attempt/grade.json', dict(status='graded',score=0))
                with self.assertRaisesRegex(ValueError, 'Engineering failure or unknown'):
                    campaign.load_trial('attempt', arm)

    def test_rejected_final_candidate_falls_back_without_holdout_training(self):
        with campaign_fixture() as (campaign, arm, root):
            seen = []
            proposals = []
            def propose(a, number, parent, paths):
                proposals.append(paths)
                self.assertTrue(all('/train/' in p for p in paths))
                return Policy(dict(id='candidate'))
            campaign.propose = propose
            def execute(job):
                seen.append(job)
                identity = job['workflow']['id']
                tid = job['task']['id']
                # Development improves; one-off confirmation exposes regression.
                score = int(identity == 'candidate') if tid.startswith('dev-') else int(identity == 'initial')
                return dict(task_id=tid,split=job['split'],policy_id=identity,
                            comparison_key='same',score=score,tokens=100,episode_status='done')
            campaign.episode = execute
            campaign.main()
            self.assertEqual(len(proposals), 1)
            receipt = campaign.read(root/'confirmation/review.json')
            self.assertEqual(receipt['arms'][arm]['reason'], 'quality_regression')
            self.assertEqual(campaign.read(root/'frozen-policies.json')['policies'][arm]['id'], 'initial')
            self.assertTrue(all(j['workflow']['id'] == 'initial' for j in seen if j['split'] == 'test'))
            confirmed = len([j for j in seen if j['out'].startswith('confirmation/')])
            campaign.main()
            self.assertEqual(len([j for j in seen if j['out'].startswith('confirmation/')]), confirmed)
            with self.assertRaises(ValueError):
                campaign.confirm({arm:Policy(dict(id='another-candidate'))})

    def test_incomplete_training_never_publishes(self):
        with campaign_fixture() as (campaign, arm, root):
            campaign.episode = lambda job: (_ for _ in ()).throw(ValueError('model_error'))
            campaign.main()
            self.assertEqual(campaign.read(root/'status.json')['state'], 'engineering_hold')
            self.assertFalse((root/'confirmation/intent.json').exists())
            self.assertFalse((root/'frozen-policies.json').exists())

    def test_plan_seal_rejects_mutated_splits(self):
        with campaign_fixture() as (campaign, arm, root):
            campaign.seal_plan()
            campaign.PLAN['confirmation'].reverse()
            with self.assertRaises(ValueError):
                campaign.seal_plan()


if __name__ == '__main__':
    unittest.main()
