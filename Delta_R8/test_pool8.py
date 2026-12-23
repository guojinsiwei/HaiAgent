import unittest

if __package__:
    from .pool8 import select, R7, REFUSED
else:
    from pool8 import select, R7, REFUSED


class TestPool(unittest.TestCase):
    def setUp(self):
        self.rows, self.ready, self.paths, self.memory = [], [], {}, {}
        self.diagnostics = {'swegym:v1'}
        for issue, repo in (('a1','a'), ('a2','a'), ('b1','b'), ('c1','c')):
            self.add('swegym:' + issue, repo)
        for issue, repo in (('v1','u'),('v2','v'),('v3','v'),('w1','w')):
            task = 'swegym:' + issue
            self.ready.append(dict(id=task, group=repo, benchmark='swegym', split='validation'))
            if issue != 'w1':
                self.paths[task] = '/history/' + issue

    def add(self, task, group):
        self.rows.append(dict(task=task, group=group, domain='swegym', split='train',
                              status='matched', state='solo',
                              parent=dict(policy={'solo':'native'}, score=0),
                              child=dict(policy={'solo':'deepen'}, score=1)))
        self.ready.append(dict(id=task, group=group, benchmark='swegym', split='train'))
        self.memory[task] = {arm:dict(applicable=1, recheck=0, rival=int(group == 'a'))
                             for arm in ('parent','child')}

    def pool(self):
        return select(self.rows, self.memory, self.ready, self.paths, self.diagnostics)

    def test_rank_blind_to_grade_tokens_and_order(self):
        def ranking():
            p = self.pool()
            return ([r['task'] for r in p['train']], [r['id'] for r in p['validation']])
        before = ranking()
        self.rows.reverse()
        self.ready.reverse()
        self.paths = dict(reversed(list(self.paths.items())))
        for i, r in enumerate(self.rows):
            r['parent'].update(score=i % 2, tokens=i**3)
            r['child'].update(score=0, tokens=10000-i)
        self.assertEqual(ranking(), before)

    def test_choose_memory_in_native_arm_only(self):
        self.memory['swegym:a1']['parent'].update(applicable=0)
        self.memory['swegym:a2']['parent'].update(applicable=0, recheck=1)
        r = self.rows[2]
        r['parent'], r['child'] = r['child'], r['parent']
        self.memory['swegym:b1']['parent'].update(applicable=0)
        self.rows[3]['parent']['policy']['solo'] = 'contrast'
        self.assertEqual(self.pool()['audit']['native_arms'],
                         {'swegym:a2':'parent', 'swegym:b1':'child'})

    def test_group_coverage_and_held_out_priority(self):
        p = self.pool()
        self.assertEqual({r['group'] for r in p['train'][:3]}, {'a','b','c'})
        self.assertEqual(p['validation'][-1]['id'], 'swegym:v1')
        self.assertEqual(p['audit']['domains']['swegym']['validation_before_r61_diagnostics'], 2)
        self.assertEqual(p['audit']['validation_without_tape_or_control'], ['swegym:w1'])
        self.assertEqual(set(p['validation_paths']), self.paths.keys())

    def test_exclude_prior_tasks(self):
        for task in R7 | REFUSED:
            self.add(task, 'd')
        p = self.pool()
        self.assertEqual(len(p['train']), 4)
        self.assertEqual(set(p['audit']['excluded_r7']), R7)
        self.assertEqual(set(p['audit']['excluded_refusal']), REFUSED)

    def test_invalid_splits_and_incomplete_memory_rejected(self):
        self.ready[-1]['group'] = 'a'
        with self.assertRaisesRegex(ValueError, 'overlap'):
            self.pool()
        self.ready[-1]['group'] = 'w'
        self.ready.append(self.ready[0])
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            self.pool()
        self.ready.pop()
        self.memory.pop('swegym:a1')
        with self.assertRaisesRegex(ValueError, 'coverage'):
            self.pool()


if __name__ == '__main__':
    unittest.main()
