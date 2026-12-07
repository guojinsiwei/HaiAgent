import unittest

from hld_gui import Bundle, Paradigm, Step
from hld_gui.schema import matches


class SchemaTests(unittest.TestCase):
    def test_roundtrip_and_canonical_identity(self):
        a = Paradigm("blocked", "step", (Step("monitor"), Step("solver")), when={"route_blocked": True})
        b = Paradigm("conflict", "step", (Step("planner"), Step("solver")), when={"evidence_conflict": True})
        bundle = Bundle((a,b))
        self.assertEqual(bundle.identity, Bundle((b,a)).identity)
        self.assertEqual(bundle.to_dict(), Bundle.from_dict(bundle.to_dict()).to_dict())
        value = bundle.to_dict()
        value['paradigms'][0]['when']['route_blocked'] = False
        self.assertTrue(a.when['route_blocked'])
        with self.assertRaises(TypeError):
            a.when['route_blocked'] = False

    def test_schema_rejects_prompt_code_or_unknown_version(self):
        for extra in ('prompt', 'python', 'score', 'roles'):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                Bundle.from_dict({**Bundle().to_dict(), extra: 'override'})
        for version in (True, 2, '1'):
            with self.assertRaises(ValueError):
                Bundle.from_dict(dict(schema_version=version,paradigms=[]))

    def test_role_and_terminal_boundaries(self):
        invalid = [lambda:Step('evaluator'), lambda:Step('solver', fresh=('plan',)),
            lambda:Paradigm('x','review',(Step('solver'),Step('critic'))),
            lambda:Paradigm('x','review',(Step('critic',when={'evidence_missing':False}),)),
            lambda:Paradigm('x','start',(Step('solver'),)),
            lambda:Paradigm('x','step',(Step('converter'),Step('solver'))),
            lambda:Paradigm('x','step',(Step('monitor'),)),
            lambda:Step('solver',when={'completion_claimed':'false'})]
        for make in invalid:
            with self.subTest(make=make), self.assertRaises(ValueError):
                make()
        self.assertFalse(matches({'route_blocked':False},{}))

    def test_caps_and_duplicate_names(self):
        p = Paradigm('x','step',(Step('solver'),))
        with self.assertRaises(ValueError):
            Bundle((p,p))
        with self.assertRaises(ValueError):
            Paradigm('too_long','step',(Step('solver'),)*13)


if __name__ == '__main__':
    unittest.main()
