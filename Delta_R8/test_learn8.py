from copy import deepcopy
import json
import unittest

if __package__:
    from .learn8 import fit, choose, replay
else:
    from learn8 import fit, choose, replay


STATE = dict(memory='applicable', rival='ready', progress='blocked')


def pair(i, scores=(1, 1), costs=(100, 80), action='contrast', *, group=None,
         domain='swegym', a=STATE, b=STATE, observed=True):
    return dict(domain=domain, task=f'task-{i}', group=group or f'group-{i}', split='train',
                opening=f'{i:064x}', control=dict(status='scored', features=a, action='continue',
                    score=scores[0], tokens=costs[0]), candidate=dict(action=action, status='scored',
                    score=scores[1], tokens=costs[1], observed=observed, features=b))


def decision(model, features=STATE, domain='swegym'):
    return choose(model, domain, features)['action']


class MidpointTraining(unittest.TestCase):
    def test_guardrail_inputs(self):
        for k, bad in [('split', 'validation'), ('opening', 'E11'), ('domain', 'test')]:
            with self.assertRaises(ValueError):
                fit([dict(pair(1), **{k: bad})], exclude='group-1')
        for k, bad in [('action', 'continue'), ('status', 'unavailable'), ('features', {}),
                       ('features', None), ('opening', 'a'*64), ('observed', 1), ('tokens', 0),
                       ('score', False), ('split', 'dev')]:
            x = pair(1)
            x['candidate'][k] = bad
            with self.assertRaises(ValueError):
                fit([x])
        with self.assertRaises(ValueError):
            fit([pair(2), pair(2, action='deepen')])

    def test_incremental_refit_and_scope(self):
        rows = [pair(1), pair(2)]
        original = deepcopy(rows)
        self.assertFalse(fit(rows[:1])['rules'])
        model = fit(rows)
        self.assertEqual(rows, original)
        self.assertEqual(model, fit(reversed(rows)))
        self.assertEqual(json.loads(json.dumps(model, allow_nan=False)), model)
        self.assertEqual(decision(model), 'contrast')
        for features in (None, {}, dict(STATE, memory='none'), dict(STATE, memory='recheck')):
            self.assertEqual(decision(model, features), 'continue')
        self.assertEqual(decision(model, STATE, 'appworld'), 'continue')
        self.assertEqual(decision(fit(rows + [pair(3,(1,0))])), 'continue')
        self.assertEqual(fit(rows, exclude='group-1'), fit(rows[1:]))

    def test_separate_arm_state_denominators(self):
        # Different tasks have the same state on opposite arms. Matching the
        # two trajectory states within a task would throw away every case.
        other = dict(STATE, memory='recheck')
        rows = [pair(1, (0,1), a=other), pair(2, (0,1), a=None),
                pair(3, (0,1), action='deepen', b=other), pair(4, (0,1), action='deepen', b=other)]
        m = fit(rows)
        s = next(c['stats'] for c in m['audit']['candidates']
                 if c['action']=='contrast' and c['when']==STATE)
        self.assertEqual(s['same_features'], 0)
        self.assertEqual(s['different_features'], 1)
        self.assertEqual(s['control_absent'], 1)
        self.assertEqual(s['conditional_delta'], 1)
        self.assertEqual(s['paired_delta'], 1)
        self.assertEqual(decision(m), 'contrast')
        self.assertEqual(decision(m, other), 'continue')

    def test_partial_matches_back_off_within_memory_only(self):
        rival = dict(STATE, rival='deferred')
        rows = [pair(1,a=rival), pair(2,b=rival)]
        model = fit(rows)
        self.assertEqual(decision(model), 'contrast')
        self.assertEqual(decision(model, rival), 'contrast')
        self.assertEqual(decision(model, dict(rival,memory='recheck')), 'continue')
        self.assertFalse(fit([pair(i, group='one') for i in range(6)])['rules'])

    def test_unobserved_attempts_are_counted(self):
        rows = [pair(1), pair(2), pair(3, (1,0), observed=False)]
        self.assertFalse(fit(rows)['rules'])
        rows.extend([pair(4,(1,0), b=None, observed=False), pair(5), pair(6)])
        rows[4]['candidate'] = dict(action='contrast', status='error')
        rows[5]['control'] = dict(action='continue', status='pending')
        m = fit(rows)
        s = next(v for v in m['audit']['assignments'] if v['action']=='contrast')
        self.assertEqual((s['assigned'],s['pairs'],s['losses'],s['observed']), (6,4,2,2))
        self.assertEqual(s['candidate']['no_opportunity'],1)
        self.assertEqual(s['candidate']['statuses']['error'],1)
        self.assertEqual(s['control']['statuses']['pending'],1)
        self.assertFalse(fit([pair(i, observed=False) for i in range(8)])['rules'])

    def test_accuracy_before_cost(self):
        rows = [pair(i, (0,1), (100,300)) for i in range(3)]
        rows += [pair(i, costs=(200,40), action='deepen') for i in range(3,6)]
        self.assertEqual(decision(fit(rows)), 'contrast')
        self.assertFalse(fit([pair(i,(0,0)) for i in range(3)])['rules'])
        self.assertFalse(fit([pair(1),pair(2),pair(3,(0,0),(1,1000))])['rules'])

    def test_assessment_by_group_and_unsupported_actions(self):
        rows = [pair(1),pair(2),pair(3),pair(4, action='deepen')]
        diag = replay(rows)
        self.assertEqual((diag['proposed'],diag['supported'],diag['unsupported']), (4,3,1))
        self.assertEqual(diag['overlapping_assignments']['pairs'],3)
        self.assertEqual(replay(rows[:2])['proposed'],0)
        self.assertEqual(replay([pair(i,group='x') for i in range(8)])['proposed'],0)

    def test_rule_features_are_minimal(self):
        rows = [pair(i,b=dict(STATE,task_id=f'case-{i}',past_text='untrusted')) for i in range(3)]
        model = fit(rows)
        self.assertEqual(decision(model),'contrast')
        self.assertNotIn('untrusted',json.dumps(model))
        self.assertNotIn('task_id',json.dumps(model))


if __name__ == '__main__':
    unittest.main()
