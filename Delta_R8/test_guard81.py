"""Regression tests for context-specific credit and safe backoff."""
import json
import unittest

if __package__:
    from .guard81 import fit
    from .test_learn8 import STATE, decision, pair
else:
    from guard81 import fit
    from test_learn8 import STATE, decision, pair


MOVING = dict(STATE, progress='advancing')
RECHECK = dict(STATE, memory='recheck')


def trial(i, state=STATE, scores=(0, 1), *, action='contrast', observed=True,
          cited=True, group=None):
    row = pair(i, scores, action=action, a=state, b=state, group=group, observed=observed)
    row['candidate'].update(actual=action, cited=cited, delivered=True, reviewed=observed)
    return row


class Guard81(unittest.TestCase):
    def test_disjoint_wins_and_executions(self):
        # Six assignments per action. Every executed Contrast lost its task.
        rows = [trial(i, observed=False) for i in range(4)]
        rows += [trial(i, MOVING, (1, 0)) for i in (4, 5)]
        rows += [trial(i, MOVING if i == 6 else RECHECK, action='deepen') for i in range(6, 12)]
        model = fit(rows)
        for state in (STATE, MOVING):
            self.assertNotEqual(decision(model, state), 'contrast')

    def test_broad_wins_never_override_local_loss(self):
        for losing in (MOVING, dict(STATE, rival='deferred')):
            with self.subTest(losing=losing):
                rows = [trial(i) for i in range(5)] + [trial(5, losing, (1, 0))]
                self.assertNotEqual(decision(fit(rows), losing), 'contrast')

    def test_a_real_check_elsewhere_does_not_credit_unsupported_wins(self):
        for missing in ({'observed': False}, {'cited': False}):
            with self.subTest(missing=missing):
                rows = [trial(i, **missing) for i in range(4)] + [trial(4, scores=(0, 0))]
                self.assertFalse(fit(rows)['rules'])

    def test_two_independent_groups_and_no_task_payload(self):
        self.assertFalse(fit([trial(i, group='one') for i in range(4)])['rules'])
        rows = [trial(0), trial(1)]
        for row in rows:
            row['candidate']['answer'] = 'private-answer'
        model = fit(rows)
        self.assertEqual(decision(model), 'contrast')
        self.assertEqual(decision(model, RECHECK), 'continue')
        self.assertEqual(decision(model, STATE, 'appworld'), 'continue')
        for rule in model['rules']:
            self.assertEqual(set(rule), {'domain', 'when', 'action', 'preference'})
            self.assertEqual(set(rule['when']), set(STATE))
            self.assertEqual(rule['preference'], {})
        self.assertNotRegex(json.dumps(model['rules']), 'private-answer|task-|group-')
