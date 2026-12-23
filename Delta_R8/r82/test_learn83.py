import copy
import json
import unittest

if __package__:
    from .learn83 import fit
else:
    from learn83 import fit


def row(i, *, domain='swegym', group=None, tool='bash', matched=False, **fields):
    b = dict(status='scored', score=0, delivered=True, in_solver_request=True,
             trial=dict(tool=tool, locator='private-symbol', witness='invented-field'),
             observed=matched, reviewed=matched, followed=False,
             checks=['labelled' if matched else 'insufficient'])
    b.update(fields)
    return dict(task=f'task-{i}', group=group or f'group-{i}', split='train',
                domain=domain, control=dict(status='scored'), candidate=b)


class Learn83(unittest.TestCase):
    def test_empty_and_single_group(self):
        self.assertEqual(fit([])['direct'], [])
        self.assertEqual(fit([row(0)])['direct'], [])
        many = [row(i, group='one-repo') for i in range(5)]
        self.assertEqual(fit(many)['direct'], [])
        self.assertEqual(fit(many+[row(6)])['direct'], ['swegym'])

    def test_domain_and_tool_are_separate(self):
        batch = [row(0), row(1, domain='appworld'), row(2, tool='read'), row(3, tool='grep')]
        self.assertEqual(fit(batch)['direct'], [])
        batch += [row(4, domain='appworld')]
        self.assertEqual(fit(batch)['direct'], ['appworld'])
        self.assertEqual(fit(batch+[row(5)])['direct'], ['appworld', 'swegym'])
        for tool in ('read', 'grep'):
            self.assertFalse(fit([row(i, tool=tool) for i in range(5)])['direct'])

    def test_actual_wire_excludes_absent_trials_and_unscored(self):
        rows = [row(0), row(1, trial=None, delivered=False, in_solver_request=False),
                row(2, in_solver_request=False), row(3, delivered=False),
                row(4, status='error'), row(5, status='pending')]
        rows[0]['control']['status'] = 'error'
        out = fit(rows)
        self.assertEqual(out['direct'], [])
        self.assertEqual(out['audit']['skipped'], dict(incomplete=3, no_trial=1, not_on_wire=2))
        self.assertEqual(out['audit']['domains']['swegym']['bash']['wire'], 0)

    def test_wire_no_observation_differs_from_no_trial(self):
        batch = [row(0, checks=[]), row(1, checks=['unrelated', 'failed', 'duplicate'])]
        out = fit(batch)
        self.assertEqual(out['direct'], ['swegym'])
        stats = out['audit']['domains']['swegym']['bash']
        self.assertEqual((stats['wire'], stats['without_checks'], stats['unmatched_groups']), (2, 1, 2))
        self.assertEqual(stats['checks'], dict(unrelated=1, failed=1, duplicate=1))

    def test_retirement_does_not_cross_tool_or_domain(self):
        history = [row(0), row(1), row(2, matched=True, domain='appworld'),
                   row(3, tool='read', matched=True, checks=['covered'])]
        prior = fit(history)
        self.assertEqual(prior['direct'], ['swegym'])
        history += [row(4, matched=True, followed=True)]
        updated = fit(history)
        self.assertFalse(updated['direct'])
        self.assertEqual(prior['direct'], ['swegym'])
        stats = updated['audit']['domains']['swegym']['bash']
        self.assertEqual((stats['observed'], stats['reviewed'], stats['followed']), (1, 1, 1))

    def test_protect_split_and_identity(self):
        for target in ('candidate', 'control', None):
            x = row(0, status='error')
            (x[target] if target else x)['split'] = 'validation'
            with self.assertRaises(ValueError):
                fit([x])
        for other in [dict(group=''), dict(task=''), dict(domain='unknown')]:
            with self.assertRaises(ValueError):
                fit([dict(row(1), **other)])
        with self.assertRaises(ValueError):
            fit([row(0), row(0, group='another')])

    def test_reject_inconsistent_receipts(self):
        for fields in [dict(observed=0), dict(checks='failed'), dict(checks=['labelled']),
                       dict(trial=dict(tool='edit'))]:
            with self.assertRaises(ValueError):
                fit([row(0, **fields)])

    def test_no_route_or_reward_learning(self):
        rows = [row(0), row(1)]
        previous = copy.deepcopy(rows)
        model = fit(rows)
        self.assertEqual(rows, previous)
        rows[0]['candidate'].update(score=1, tokens=123, action='deepen', answer='private-answer')
        rows[1]['candidate'].update(score=1, tokens=456, action='contrast')
        self.assertEqual(model, fit(reversed(rows)))
        self.assertEqual(set(model), {'direct', 'audit'})
        self.assertNotRegex(json.dumps(model, allow_nan=False), 'task-|group-|private|invented|deepen|contrast')


if __name__ == '__main__':
    unittest.main()
