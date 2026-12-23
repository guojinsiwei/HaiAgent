from copy import deepcopy
import json
import unittest

if __package__:
    from .learn9 import choose, evaluate, fit
else:
    from learn9 import choose, evaluate, fit


STATE = dict(memory='applicable', rival='ready', progress='blocked')


def train(i, scores=(0, 1, 0), **changes):
    h = f'{i:064x}'
    r = dict(task=f'task-{i}', group=f'group-{i}', domain='appworld', split='train',
             opening=h, features=dict(STATE))
    for name, action, score in zip(('control', 'deepen', 'contrast'),
                                   ('continue', 'deepen', 'contrast'), scores):
        r[name] = dict(action=action, status='scored', score=score, opening=h)
    r.update(changes)
    return r


def val(i, scores=(0, 1), action='deepen', **changes):
    r = train(i, (scores[0], 0, 0), split='validation', **changes)
    del r['deepen'], r['contrast']
    r['learned'] = dict(r['control'], action=action, score=scores[1])
    if action == 'continue':
        r['learned']['reused'] = 'control'
    return r


class ForkTraining(unittest.TestCase):
    def test_strict_net_wins(self):
        self.assertFalse(fit([])['rules'])
        self.assertFalse(fit([train(1), train(2, group='group-1')])['rules'])
        for scores in [[(0, 1, 0), (1, 0, 0)], [(1, 1, 1)]*2, [(1, 0, 0)]*2,
                       [(1, 0, 1), (0, 1, 0)]]:
            self.assertFalse(fit([train(i, s) for i, s in enumerate(scores)])['rules'])
        contrast = fit([train(1, (0, 0, 1)), train(2, (1, 1, 1))])
        self.assertEqual(choose(contrast, 'appworld', STATE), 'contrast')
        loss = train(2, (1, 0, 1))
        self.assertEqual(choose(fit([train(0), train(1), loss]), 'appworld', STATE), 'deepen')

    def test_fallback_only_across_rival(self):
        data = [train(1), train(2, features=dict(STATE, rival='none'))]
        model = fit(data)
        self.assertEqual(choose(model, 'appworld', dict(STATE, rival='deferred')), 'deepen')
        self.assertEqual(choose(model, 'swegym', STATE), 'continue')
        for f in [None, dict(STATE, memory='recheck'), dict(STATE, progress='advancing')]:
            self.assertEqual(choose(model, 'appworld', f), 'continue')
        for s in [(0, 0, 1), (1, 0, 0), (1, 1, 1)]:
            updated = fit(data+[train(3, s, features=dict(STATE, rival='deferred'))])
            self.assertEqual(choose(updated, 'appworld', dict(STATE, rival='deferred')), 'continue')

    def test_shared_winners_prefer_a_winner_over_inferior_baseline(self):
        data = [train(1, (0, 1, 1)), train(2, (0, 1, 1))]
        self.assertEqual(choose(fit(data), 'appworld', STATE), 'deepen')
        self.assertEqual(choose(fit(data[::-1]), 'appworld', STATE), 'deepen')

    def test_exact_tie_break_is_independent_of_pool(self):
        data = [train(1), train(2, (0, 0, 1))]
        data.extend(train(i, (0, 0, 1), features=dict(STATE, rival='none')) for i in range(3, 8))
        model = fit(data)
        self.assertEqual(choose(model, 'appworld', STATE), 'deepen')
        self.assertEqual(choose(model, 'appworld', dict(STATE, rival='none')), 'contrast')

    def test_no_cost_or_process_filter_and_no_mutation(self):
        rows = [train(1), train(2)]
        original = deepcopy(rows)
        model = fit(rows)
        self.assertEqual(original, rows)
        for r in rows:
            r['deepen'].update(tokens=10**12, observed=False, delivered=False, followed=False)
            r['control'].update(tokens=1)
            r['contrast'].update(tokens=0, reviewed=True, answer='private-payload')
        self.assertEqual(fit(reversed(rows)), model)
        self.assertEqual(json.loads(json.dumps(model, allow_nan=False)), model)
        self.assertNotRegex(json.dumps(model), 'task-|group-|payload|tokens')
        for r in rows:
            r['contrast']['score'] = 1
        self.assertEqual(choose(fit(rows), 'appworld', STATE), 'deepen')
        for r in rows:
            r['control']['score'] = 1
        self.assertFalse(fit(rows)['rules'])

    def test_incomplete_triple_cannot_vote(self):
        for name in ('control', 'deepen', 'contrast'):
            r = train(1)
            r[name]['status'] = 'error'
            del r[name]['score']
            m = fit([r, train(2)])
            self.assertEqual(m['audit']['matched'], 1)
            self.assertFalse(m['rules'])
            del r[name]
            with self.assertRaises(ValueError):
                fit([r])

    def test_reject_bad_data(self):
        for q in [dict(split='validation'), dict(opening='bad'),
                  dict(features=dict(STATE, future_score=1)), dict(group='')]:
            with self.assertRaises(ValueError):
                fit([train(1, **q)])
        for q in [dict(score=True), dict(score=2), dict(status='pending'),
                  dict(split='validation'), dict(opening='a'*64), dict(action='deepen'),
                  dict(features=dict(STATE, memory='none')), dict(reused='control')]:
            r = train(1)
            r['contrast'].update(q)
            with self.assertRaises(ValueError):
                fit([r])
        with self.assertRaises(ValueError):
            fit([train(1), train(2, task='task-1')])
        with self.assertRaises(ValueError):
            fit([train(1), train(1, task='new')])


class Validation(unittest.TestCase):
    def setUp(self):
        self.m = fit([train(1), train(2)])

    def test_wins_can_outweigh_losses(self):
        rows = [val(3), val(4), val(5, (1, 0)),
                val(6, (1, 1), 'continue', domain='swegym')]
        out = evaluate(rows, self.m)
        self.assertTrue(out['eligible'])
        self.assertEqual((out['wins'], out['losses'], out['ties']), (2, 1, 1))
        self.assertEqual((out['fallbacks'], out['interventions']), (1, 3))
        self.assertEqual((out['net_gain'], out['pass_delta']), (1, .25))
        self.assertEqual(out['passes'], {'control': 2, 'learned': 3})
        self.assertEqual(out['success_rate'], {'control': .5, 'learned': .75})
        self.assertEqual(out['by_domain']['swegym']['pass_delta'], 0)

    def test_neutral_or_incomplete_cannot_advance(self):
        self.assertFalse(evaluate([], self.m)['eligible'])
        self.assertFalse(evaluate([val(3, (1, 1))], self.m)['eligible'])
        r = val(4)
        r['learned']['status'] = 'error'
        del r['learned']['score']
        out = evaluate([val(3), r], self.m)
        self.assertFalse(out['eligible'])
        self.assertEqual((out['matched'], out['incomplete']), (1, 1))
        self.assertEqual(out['passes'], {'control': 0, 'learned': 1})

    def test_exclude_training_identities_even_on_error(self):
        t = train(2)
        t['control']['status'] = 'error'
        m = fit([train(1), t])
        for v in [val(3, (1, 1), 'continue', group='group-2'),
                  val(3, (1, 1), 'continue', task='task-2'),
                  val(2, (1, 1), 'continue', task='new', group='other')]:
            with self.assertRaises(ValueError):
                evaluate([v], m)
        with self.assertRaises(ValueError):
            evaluate([val(3), val(3)], self.m)
        with self.assertRaises(ValueError):
            evaluate([val(3)], dict(rules=[]))

    def test_verify_action_and_reuse(self):
        for r in [val(3, action='contrast'), val(3, action='continue', domain='swegym')]:
            with self.assertRaises(ValueError):
                evaluate([r], self.m)
        alias = val(3, (0, 0), 'continue', domain='swegym')
        alias['learned']['job'] = 'new-paid-run'
        with self.assertRaises(ValueError):
            evaluate([alias], self.m)
        r = val(3)
        r['learned']['reused'] = 'control'
        with self.assertRaises(ValueError):
            evaluate([r], self.m)


if __name__ == '__main__':
    unittest.main()
