from copy import deepcopy
import json
import unittest

if __package__:
    from .validation8 import evaluate, fixed, fixed_audit
    from .test_learn8 import pair, STATE
else:
    from validation8 import evaluate, fixed, fixed_audit
    from test_learn8 import pair, STATE


def sample():
    def arm(act, tokens):
        return dict(actual=act, features=STATE, observed=act!='continue',
                    score=1, tokens=tokens, status='scored')
    return [dict(domain='swegym', group=f'g{i}', task=f't{i}', split='validation',
                 control=arm('continue',100), fixed=arm('deepen',90),
                 learned=arm('contrast',80)) for i in range(8)]


class Validation(unittest.TestCase):
    def test_training_assignment(self):
        rows = [pair(0, (0,1), (100,500)), pair(1, (1,0), b=None, observed=False),
                pair(2, costs=(100,30), action='deepen'),
                pair(3, (0,1), (100,500), domain='appworld'),
                pair(4, action='deepen', domain='appworld')]
        self.assertEqual(fixed(rows), dict(swegym='deepen',appworld='contrast'))
        self.assertEqual(fixed_audit(rows)['swegym']['contrast']['matched'],2)
        rows[1]['candidate']['status']='error'
        self.assertEqual(fixed(rows)['swegym'],'contrast')
        self.assertEqual(fixed([]), dict(swegym='deepen', appworld='deepen'))

    def test_replication_cost(self):
        rows=sample()
        before=deepcopy(rows)
        r=evaluate(rows)
        self.assertEqual(rows,before)
        self.assertEqual(json.loads(json.dumps(r,allow_nan=False)),r)
        self.assertEqual((r['matched'],r['common']),(8,8))
        self.assertEqual(r['arms']['learned']['common_tokens'],640)
        self.assertEqual(r['recommendation']['decision'],'candidate_for_replication')
        for row in rows:
            row['group']='only'
        self.assertFalse(evaluate(rows)['recommendation']['eligible'])

    def test_complete_triples_and_independent_pair_denominators(self):
        rows=sample()
        rows[0]['fixed']=dict(status='error')
        rows[1]['control']['score']=0
        r=evaluate(rows)
        self.assertEqual((r['assigned'],r['matched'],r['common']),(8,7,6))
        self.assertEqual(r['arms']['control']['passes'],6)
        self.assertEqual(r['arms']['learned']['tokens'],560)
        self.assertEqual(r['comparisons']['learned_vs_control']['matched'],8)
        self.assertEqual(r['comparisons']['learned_vs_fixed']['matched'],7)
        self.assertFalse(r['recommendation']['eligible'])

    def test_noop_or_identical_arms(self):
        for k in ('fixed','control'):
            rows=sample()
            for row in rows:
                row['learned']=dict(row[k], reused=k)
            r=evaluate(rows)
            self.assertEqual(r['arms']['learned']['tokens'],r['arms'][k]['tokens'])
            self.assertEqual(r['arms']['learned']['reused'],{k:8})
            self.assertFalse(r['recommendation']['eligible'])
            rows[0]['learned']['tokens']+=1
            with self.assertRaises(ValueError):
                evaluate(rows)

    def test_observed_choices_and_regressions(self):
        rows=sample()
        rows[0]['control']['score']=rows[0]['fixed']['score']=0
        rows[0]['learned']['tokens']=2000
        self.assertTrue(evaluate(rows)['recommendation']['eligible'])
        rows[0]['learned']['observed']=False
        self.assertFalse(evaluate(rows)['recommendation']['eligible'])
        rows[0]['learned']['observed']=True
        rows[1]['learned']['score']=0
        self.assertFalse(evaluate(rows)['recommendation']['eligible'])
        for row in rows:
            for k in ('control','fixed','learned'):
                row[k]['score']=0
        self.assertIsNone(evaluate(rows)['comparisons']['learned_vs_fixed']['common_saving'])
        self.assertFalse(evaluate(rows)['recommendation']['eligible'])

    def test_no_fixed_opportunity_is_not_a_policy_difference(self):
        rows=sample()
        for r in rows:
            r['fixed'].update(features=None, actual=None, observed=False)
        report=evaluate(rows)
        self.assertEqual(report['comparisons']['learned_vs_fixed']['distinct'],0)
        self.assertFalse(report['recommendation']['eligible'])

    def test_isolation(self):
        rows=sample()
        for fn,bad in [(fixed,rows),(evaluate,[pair(1)]),(evaluate,rows+rows[:1])]:
            with self.assertRaises(ValueError):
                fn(bad)
        rows[0]['fixed']['group']='other'
        with self.assertRaises(ValueError):
            evaluate(rows)
