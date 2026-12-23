import copy
import unittest

if __package__:
    from .choose_auto import choose
else:
    from choose_auto import choose


def sample(domain, group, i=1, split='train'):
    name = group+'_'+str(i) if domain=='appworld' else 'org__'+group+'-'+str(i)
    return dict(id=domain+':'+name, benchmark=domain, split=split,
                group=domain+(':' if domain=='appworld' else ':org/')+group)


def pool():
    return [sample(domain, g, i) for g in 'abcdef' for i in (1, 2)
            for domain in ('swegym','appworld')]


def scores(row, *values):
    return [dict(task=row['id'], group=row['group'], score=v) for v in values]


class TestChooseAuto(unittest.TestCase):
    def test_disjoint_balanced_reproducible(self):
        items = pool()
        inv = dict(rows=[x for r in items for x in scores(r, 1)])
        original = copy.deepcopy((items, inv))
        picks = choose(items, inv, [4, 8, 2], 13)
        self.assertEqual((items, inv), original)
        self.assertEqual(picks, choose(items[::-1], dict(rows=inv['rows'][::-1]), [4, 8, 2], 13))
        self.assertNotEqual(picks, choose(items, inv, [4, 8, 2], 17))
        self.assertEqual(len({r['id'] for batch in picks for r in batch}), 14)
        for batch, n in zip(picks, [4, 8, 2]):
            self.assertEqual(len(batch), n)
            self.assertEqual(sum(r['benchmark']=='appworld' for r in batch), n//2)
            self.assertEqual(len(set(r['group'] for r in batch)), n)
            self.assertTrue(all(r in items and 'score' not in r for r in batch))

    def test_holdouts_and_siblings_are_excluded_without_reading_scores(self):
        items = pool()
        holdout = [sample(d,'a',3)['id'] for d in ('appworld','swegym')]
        items += [sample('swegym','b',3,'validation'),sample('appworld','b',3,'test')]
        history = [dict(task=sample(d,'c',3)['id'], group=sample(d,'c')['group'],
                        split='validation') for d in ('appworld','swegym')]
        picks = choose(items, dict(rows=history, holdout=holdout), [12], 'frozen')[0]
        self.assertEqual({r['group'] for r in picks}, {r['group'] for r in pool()
                                                      if r['group'][-1] in 'def'})

    def test_disputed_tasks_are_spread_across_generations(self):
        items = pool()
        inv = dict(rows=[x for r in items if r['id'][-1]=='1' and r['group'][-1] in 'ab'
                         for x in scores(r, 0, 1)])
        batches = choose(items, inv, [4,4], 7)
        for batch in batches:
            for r in batch[:2]:
                self.assertIn(r['group'][-1], 'ab')
                self.assertEqual(r['id'][-1], '1')

    def test_group_rate_is_task_balanced(self):
        items = pool()
        inv = dict(rows=[])
        for r in items:
            values = [0]*20 if r['group'][-1]=='c' and r['id'][-1]=='1' else [1]
            inv['rows'] += scores(r,*values)
        picks = choose(items, inv, [2], 7)[0]
        self.assertTrue(all(r['group'][-1]=='c' for r in picks))

    def test_invalid_inputs(self):
        for sizes in ([], [0], [1], [2.0], [2,24]):
            with self.subTest(sizes=sizes), self.assertRaises(ValueError):
                choose(pool(), dict(rows=[]), sizes, 0)
        rows = pool()
        with self.assertRaises(ValueError):
            choose(rows + rows[:1], dict(rows=[]), [4], 0)
        with self.assertRaises(ValueError):
            choose(rows, dict(rows=scores(rows[0],None)), [4], 0)
        with self.assertRaises(ValueError):
            choose(rows, dict(rows=[dict(scores(rows[0],1)[0],group='different')]), [4], 0)


if __name__=='__main__':
    unittest.main()
