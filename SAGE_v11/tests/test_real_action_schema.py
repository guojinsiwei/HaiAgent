from io import BytesIO
import unittest

from PIL import Image
from sage11.actions import Action, single_action_retry


class LiteralRetryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        buffer = BytesIO()
        Image.new("RGB", (1600, 900)).save(buffer, format="PNG")
        cls.frame = buffer.getvalue()

    def test_coordinates_and_modifier_retain_the_solver_intent(self):
        cases = [
            ('{"kind":"click","args":{"point":[1256,631]}}', Action("click", {"x":1256,"y":631})),
            ('{"kind":"click","args":{"point":[388,77],"bbox":[361,66,415,88]}}',
             Action("click", {"x":388,"y":77})),
            ('{"kind":"hotkey","args":{"keys":["ctrl","click"],"x":1334,"y":499}}',
             Action("click", {"x":1334,"y":499,"modifiers":["ctrl"]})),
            ('```json\n{"kind":"done","args":{"answer":"done"}}\n```', Action("done", {"answer":"done"})),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(single_action_retry(raw,self.frame),expected)

    def test_conflicts_fail_before_dispatch(self):
        for raw in (
            '{"kind":"drag","args":{"x":1185,"y":589,"to_x":993,"y":620}}',
            '{"kind":"click","args":{"point":[2,1],"bbox":[4,3,8,7]}}',
            '{"kind":"click","args":{"point":[1600,8]}}',
            '{"kind":"click","args":{"point":[true,5]}}',
            '{"kind":"click","args":{"point":[5,9],"x":5,"y":9}}',
            '{"kind":"hotkey","args":{"keys":["ctrl","click"]}}',
            '{"kind":"hotkey","args":{"keys":["a","click"],"x":2,"y":9}}',
            '{"kind":"hotkey","args":{"keys":["ctrl","ctrl","click"],"x":2,"y":9}}',
            '{"kind":"hotkey","args":{"keys":["ctrl","click"],"x":2,"y":900}}',
            'Click twice.\n```json\n{"kind":"click","args":{"point":[2,1]}}\n```',
            '```json\n{"kind":"done","args":{"answer":"ok"}}\n```\nThen wait.',
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                single_action_retry(raw,self.frame)
