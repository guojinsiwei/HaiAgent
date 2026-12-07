"""Exercise the same literal replies stored by the 2026-11-26 protocol audit."""
import json
import unittest
from dataclasses import asdict
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

from PIL import Image
from sage7.actions import parse_sequence
from sage7.client import OpenCUAClient
from sage7.core import Graph
from sage7.maintenance import recovery_intent
from sage7.osworld import OSWorldEnvironment


WORKSPACE = Path(__file__).resolve().parents[2]
ARCHIVE = WORKSPACE / "SAGE_v6/runs/retrain72-20261126/repair3"


class HistoricalActionReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        stream = BytesIO()
        Image.new("RGB", (1920, 1080)).save(stream, format="PNG")
        cls.png = stream.getvalue()

    def test_archived_solver_replies(self):
        raw = {}
        for name in ("EVIDENCE.json", "FINAL-OLD-ERRORS.json"):
            for arm, group in json.loads((ARCHIVE / name).read_text("utf-8-sig")).items():
                for case in group["errors"]:
                    for error in case["errors"]:
                        if "text" in error:
                            key = arm, case["out"], error.get("source_request")
                            if key in raw:
                                self.assertEqual(raw[key], error["text"])
                            raw[key] = error["text"]
        reference = json.loads((ARCHIVE / "TRACE-REPLAY.json").read_text("utf-8-sig"))["rows"]
        self.assertEqual(len(reference), 14)
        for row in reference:
            key = row["arm"], row["case"], row["request"]
            with self.subTest(key=key):
                if row["recovered"]:
                    self.assertEqual([asdict(a) for a in parse_sequence(raw[key], self.png)], row["actions"])
                else:
                    with self.assertRaises(ValueError):
                        parse_sequence(raw[key], self.png)

    def test_contradictory_or_partial_blocks_never_dispatch_a_prefix(self):
        click = 'pyautogui.click(10, 20)'
        malformed = [
            '```python\n' + click + '\n```\n```python\n' + click + '\n(\n```',
            '```json\n{"kind":"click","args":{"x":10,"y":20}}\n' + click + '\n```',
            '{"kind":"click","args":{"x":10,"y":20}}\n' + click,
            '```python\n' + click + '\ncomputer.terminate(status="success", answer="done")\n```',
            click + '\n```python\npyautogui.click(11, 20)',
        ]
        for text in malformed:
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_sequence(text, self.png)
            with self.subTest(repaired=text), self.assertRaises(ValueError):
                recovery_intent(text, self.png)

    def test_drag_to_keeps_native_cursor_start(self):
        env = object.__new__(OSWorldEnvironment)
        env.png, env.step = self.png, Mock()
        action, = parse_sequence('pyautogui.dragTo(1005, 620)', self.png)
        env.execute(action)
        env.step.assert_called_once_with('pyautogui.dragTo(1005,620,duration=0.5)')

    def test_default_graph_matches_the_selected_v4_policy(self):
        source = WORKSPACE / "HLD_GUI/runs/frozen100-20261129/workflow-source-verified.json"
        evidence = json.loads(source.read_text("utf-8-sig"))
        self.assertEqual(Graph().identity, evidence["source_graph_id"])
        self.assertEqual(Graph().to_dict(), evidence["source_graph"])

    def test_solver_repair_uses_json_only_on_the_retry(self):
        sdk = Mock()
        create = sdk.chat.completions.create
        create.return_value.choices = []
        create.return_value.usage = None
        client = OpenCUAClient(base_url="offline", api_key="offline", client=sdk)
        for role, state, json_mode in [
            ("solver", {}, False), ("solver", {"_action_format_retry": True}, True),
            ("solver", {}, False), ("critic", {"_action_format_retry": True}, False),
        ]:
            client.complete(role, {"original_task": "Open the file", **state}, [("Current", self.png)])
            payload = create.call_args.kwargs
            self.assertEqual(payload.get("response_format"), {"type": "json_object"} if json_mode else None)
            if json_mode:
                self.assertNotIn("Return one python code block", payload["messages"][0]["content"])
            context, current = [json.loads(item["text"].split("\n", 1)[1]) for item in payload["messages"][1]["content"][:2]]
            self.assertEqual({**context, **current}, {"original_task": "Open the file", **state})
