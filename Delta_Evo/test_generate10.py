import json
import unittest
from unittest.mock import Mock

if __package__:
    from .generate10 import fingerprint, generate, validate
else:
    from generate10 import fingerprint, generate, validate


def rule(when='repeat', steps='propose switch execute_4'):
    return dict(when=when.split(), steps=steps.split())


def program(*rules):
    return dict(diagnosis='Revisit assumptions before committing to a different mechanism.',
                rules=list(rules or [rule()]))


def payload(ask, index):
    return json.loads(ask.call_args_list[index].args[0].splitlines()[-1])


class WorkflowSynthesis(unittest.TestCase):
    def test_interpretable_generation_and_lineage(self):
        prior = program(rule('miss'))
        history = [dict(workflow=prior, split='train', wins=1, losses=3)]
        diagnostics = [dict(repeats=12, changes=2)]
        parent = program()
        child = program(rule('repeat memory', 'recall decompose challenge propose choose execute_2 reassess'),
                        rule('failure', 'challenge propose compare switch execute_6 reassess'))
        ask = Mock(return_value=json.dumps([child]))
        self.assertEqual(generate(parent, diagnostics, history, 3, 1, ask), [child])
        data = payload(ask, 0)
        self.assertEqual((data['generation'], data['incumbent'], data['diagnostics'],
                          data['earlier_trials']), (3, parent, diagnostics, history))
        self.assertEqual(ask.call_count, 1)

    def test_novelty_is_behavioral(self):
        a = program(rule('repeat memory'), rule())
        b = dict(program(), diagnosis='A different explanation')
        self.assertEqual(fingerprint(a), fingerprint(b))
        first = rule('repeat memory', 'challenge propose switch execute_2')
        second = rule('miss')
        self.assertEqual(fingerprint(program(first, second)),
                         fingerprint(program(dict(first, when=['memory', 'repeat']), second)))
        self.assertNotEqual(fingerprint(program(first, second)), fingerprint(program(second, first)))

    def test_preserves_valid_candidates_and_repairs_only_missing(self):
        prior = program(rule('miss'))
        child = program(rule('stalled'))
        other = program(rule('failure'))
        ask = Mock(side_effect=[json.dumps([child, prior]), json.dumps(other)])
        self.assertEqual(generate(None, [], [dict(workflow=prior)], 2, 2, ask), [child, other])
        repair = payload(ask, 1)
        self.assertEqual(repair['accepted'], [child])
        self.assertEqual(repair['remaining'], 1)
        self.assertIn('duplicate', repair['rejections'][0])
        self.assertIsNone(repair['incumbent'])

    def test_rejects_invalid_and_dangerous_programs(self):
        for obj in (dict(program(), code='shell'), program(dict(rule(), tool='write')),
                    program(rule('repeat repeat')), program(rule('injected')),
                    program(rule('memory')), program(rule(), rule('repeat rival')),
                    program(rule('repeat', 'propose choose execute_6')),
                    program(rule('repeat', 'challenge challenge propose switch execute_4')),
                    program(rule('repeat', 'propose switch execute_2 eval')),
                    program(rule('repeat', 'propose switch execute_99')),
                    program(rule('repeat', 'challenge recall decompose propose compare switch execute_6 reassess'))):
            with self.subTest(obj=obj), self.assertRaises(ValueError):
                validate(obj)

    def test_strict_json_repair_and_no_silent_fallback(self):
        duplicate_key = '{"diagnosis":"injected",' + json.dumps(program())[1:]
        for malformed in [duplicate_key, '[null]', 'invalid', json.dumps(program(rule('rival'))),
                          json.dumps([program(), program()])]:
            ask = Mock(return_value=malformed)
            with self.subTest(reply=malformed), self.assertRaisesRegex(ValueError, 'incomplete synthesis'):
                generate(None, [], [], 1, 1, ask)
            self.assertEqual(ask.call_count, 2)
            self.assertTrue(payload(ask, 1)['rejections'])
            self.assertNotIn('injected', ask.call_args_list[1].args[0])

    def test_no_holdout_or_blind_transport_retry(self):
        ask = Mock(side_effect=TimeoutError)
        with self.assertRaises(ValueError):
            generate(None, [], [dict(rows=[dict(split='validation')])], 1, 1, ask)
        self.assertFalse(ask.called)
        with self.assertRaises(TimeoutError):
            generate(None, [], [], 1, 1, ask)
        self.assertEqual(ask.call_count, 1)


if __name__ == '__main__':
    unittest.main()
