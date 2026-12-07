import json
import unittest
from hashlib import sha256

from sage11.context import with_memory
from sage11.memory import CONTEXT_BYTES, TaskMemory


def frame(step):
    return sha256(str(step).encode()).hexdigest()


def probe(question, route):
    return dict(question=question, route=route, observation="Menu is visible",
                outcome="open", next_check="Inspect this menu.")


class MemoryDeliveryTests(unittest.TestCase):
    def test_current_report_group_keeps_literal_evidence_and_source_on_refresh(self):
        m = TaskMemory()
        points = [dict(item="Report.ods", status="pending", evidence="The report is open."),
                  dict(item="report.ods", status="blocked", evidence="The file picker is closed.")]
        report = dict(checkpoints=points)
        for step in (1, 2):
            m.record_monitor(step, frame(step), report)
        state = dict(monitor=report, checkpoints=points)
        now = with_memory("planner", state, m, step=2, frame_id=frame(2))["episode_memory"]
        self.assertEqual(now["current_evidence"], dict(step=2, frame_id=frame(2), omitted=0,
            pending={"Report.ods": points[0]["evidence"]}, blocked={"report.ods": points[1]["evidence"]}))
        later = with_memory("planner", state, m, step=3, frame_id=frame(3))["episode_memory"]
        self.assertNotIn("current_evidence", later)

    def test_long_multilingual_items_have_bounded_group_with_counted_omissions(self):
        m = TaskMemory()
        points = [dict(item=f"{i} 文档" + "界" * 45, status="pending", evidence="未确认" * 50)
                  for i in range(32)]
        report = dict(checkpoints=points)
        m.record_monitor(1, frame(1), report)
        for role in ("solver", "planner"):
            packet = with_memory(role, dict(monitor=report, checkpoints=points), m,
                                 step=1, frame_id=frame(1))["episode_memory"]
            self.assertLessEqual(len(json.dumps(packet)), CONTEXT_BYTES[role])
            group = packet["current_evidence"]
            self.assertGreater(group["omitted"], 0)
            self.assertEqual(group["omitted"] + len(group["pending"]), len(points))
            for name, excerpt in group["pending"].items():
                actual = next(p for p in points if p["item"] == name)
                self.assertTrue(actual["evidence"].startswith(excerpt.removesuffix("...")))

    def test_conflicting_visible_reference_does_not_update_another_route(self):
        m = TaskMemory()
        a = probe("Which format?", "Inspect title")
        b = probe("Which size?", "Inspect properties")
        for step, note in enumerate((a, b), 1):
            m.record_monitor(step, frame(step), {"probe": note})
        state = with_memory("monitor", {}, m, step=3, frame_id=frame(3))
        visible = {r["route"]:r["route_ref"] for r in state["episode_memory"]["records"] if r["kind"] == "probe"}
        conflict = dict(b, continues=visible[a["route"]], outcome="supported")
        self.assertIsNone(m.bind_probe(conflict, state))
        self.assertIsNone(m.bind_probe(dict(conflict, question="What size?"), state))
        self.assertIsNone(m.bind_probe(dict(conflict, route="Properties panel"), state))
        right = m.bind_probe(dict(conflict, continues=visible[b["route"]]), state)
        self.assertEqual((right["question"], right["route"]), (b["question"], b["route"]))

    def test_middle_click_is_recorded_after_save(self):
        m = TaskMemory()
        m.record_effect(1, frame(1), {"kind": "hotkey", "args": {"keys": ["ctrl", "s"]}})
        m.record_effect(2, frame(2), {"kind": "middle_click", "args": {"x": 10, "y": 12}})
        receipt, = m.observed_actions(step=2)
        self.assertEqual((receipt["later_gui_step"], receipt["later_gui_kind"]), (2, "middle_click"))
