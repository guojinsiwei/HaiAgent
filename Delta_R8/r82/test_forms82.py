import copy
import json
import unittest

if __package__:
    from .forms82 import fit, form, prequential
else:
    from forms82 import fit, form, prequential


def pair(i, tool='grep', observed=False, *, group=None, locator='symbol'):
    return dict(task=f'task-{i}', group=group or f'group-{i}', domain='appworld', split='train',
                control=dict(status='scored', score=0),
                candidate=dict(status='scored', score=1, action='deepen', observed=observed,
                               delivered=True, trial=dict(tool=tool, locator=locator)))


class Forms(unittest.TestCase):
    def test_form_scope(self):
        self.assertIsNone(form(None))
        for tool, locator, name in [('bash', '/app/a_b.py', 'script_path'),
                                    ('bash', '/app/sub/m.py', 'other'),
                                    ('bash', '/app/../m.py', 'other'),
                                    ('bash', 'v.py', 'other'),
                                    ('read', '/app/check.py', 'read'),
                                    ('glob', '*.py', 'other'),
                                    ('grep', 'abc', 'grep')]:
            self.assertEqual(form(dict(tool=tool, locator=locator)), name)
        self.assertFalse(fit([pair(i, 'read') for i in range(2)])['rewrite'])
        self.assertFalse(fit([pair(i, 'bash') for i in range(2)])['rewrite'])

    def test_distinct_groups_and_full_retirement(self):
        first = [pair(1, group='same'), pair(2, group='same')]
        second = [pair(3), pair(4, 'bash', locator='/app/check.py'),
                  pair(5, 'bash', locator='/app/read.py')]
        third = [pair(6, observed=True)]
        self.assertFalse(fit(first)['rewrite'])
        self.assertEqual(fit(first+second)['rewrite'], ['grep', 'script_path'])
        self.assertEqual(fit(first+second+third)['rewrite'], ['script_path'])
        result = prequential([first, second, third])
        self.assertEqual(result[1]['flagged'], 0)
        self.assertEqual(result[2]['false_positives'], 1)
        self.assertEqual(result[2]['retired'], ['grep'])

    def test_training_only_and_no_duplicates(self):
        for part in (None, 'control', 'candidate'):
            r = pair(0)
            (r if part is None else r[part])['split'] = 'validation'
            with self.assertRaises(ValueError):
                fit([r])
        with self.assertRaises(ValueError):
            prequential([[pair(1)], [pair(1)]])

    def test_missing_data_cannot_train(self):
        rows = [pair(i) for i in range(4)]
        rows[0]['control']['status'] = 'pending'
        rows[1]['candidate']['status'] = 'error'
        rows[2]['candidate'].update(delivered=False, trial=None)
        model = fit(rows)
        self.assertFalse(model['rewrite'])
        self.assertEqual(model['audit']['incomplete'], 2)
        self.assertEqual(model['audit']['undelivered'], 1)
        self.assertEqual(model['audit']['delivered'], 1)
        for key, value in [('trial', None), ('observed', 0), ('adopted', 1)]:
            r = pair(1)
            r['candidate'][key] = value
            with self.assertRaises(ValueError):
                fit([r])

    def test_adoption_distinct_from_matching(self):
        rows = [pair(1, observed=True), pair(2), pair(3)]
        self.assertIsNone(fit(rows)['audit']['adoption_rate'])
        rows[0]['candidate']['adopted'] = False
        rows[1]['candidate']['adopted'] = True
        a = fit(rows)['audit']
        self.assertEqual(a['adoption_labeled'], 2)
        self.assertEqual(a['adoption_rate'], .5)
        self.assertEqual(a['observation_rate'], 1/3)

    def test_no_reward_or_task_content_in_policy(self):
        rows = [pair(1), pair(2)]
        before = copy.deepcopy(rows)
        model = fit(rows)
        self.assertEqual(rows, before)
        rows[1]['candidate'].update(score=0, tokens=900, trial=dict(tool='grep', locator='secret'))
        self.assertEqual(model, fit(reversed(rows)))
        self.assertNotRegex(json.dumps(model, allow_nan=False), 'task-|group-|secret')

    def test_frozen_hints_are_evaluated_on_next_wave(self):
        waves = [[pair(1), pair(2, 'bash', locator='/app/a.py')],
                 [pair(3), pair(4, 'bash', locator='/app/b.py')],
                 [pair(5), pair(6, 'bash', locator='/app/c.py'), pair(7, 'read', True)]]
        a, b, c = prequential(waves)
        self.assertEqual(a['after'], [])
        self.assertEqual(b['rewrite'], [])
        self.assertEqual(c['rewrite'], ['grep', 'script_path'])
        self.assertEqual((c['hits'], c['false_positives'], c['missed']), (2, 0, 0))


if __name__ == '__main__':
    unittest.main()
