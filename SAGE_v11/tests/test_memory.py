import hashlib
from io import BytesIO
import json
import unittest
from unittest.mock import patch

from PIL import Image
from sage11 import memory as module
from sage11.memory import CONTEXT_BYTES, ENTRY_LIMITS, TaskMemory


def frame(step):
    data = BytesIO()
    Image.new("RGB", (8, 8), (step % 256, step // 256, 91)).save(data, "PNG")
    png = data.getvalue()
    return hashlib.sha256(png).hexdigest(), png


def probe(question, route, outcome, note, next_check="Inspect the saved setting"):
    return dict(question=question, route=route, outcome=outcome, observation=note, next_check=next_check)


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.memory = TaskMemory()

    def remember(self, step, *, png=True, **result):
        digest, data = frame(step)
        self.memory.record_monitor(step, digest, result, data if png else None)
        return digest

    def recall(self, role="planner", query="", step=100):
        return self.memory.context(role, query, step=step, frame_id=frame(step)[0])["records"]

    def test_old_specific_object_and_unresolved_route_survive_navigation(self):
        h = self.remember(1, checkpoints=[dict(item="DataLake.ods", status="done", evidence="saved in Archive")])
        self.remember(2, probe=probe("How to verify a formula?", "Inspect saved document", "open", "file not reopened"))
        for i in range(3, 38):
            self.remember(i, evidence=f"Opened menu {i}")
        rows = self.recall("solver", "Reopen DataLake.ods in Archive")
        self.assertEqual(rows[0]["frame_id"], h)
        self.assertEqual(rows[1]["prior_next_check"], "Inspect the saved setting")
        self.assertIn(h, self.memory.archive())

    def test_same_question_different_routes_and_different_outcomes_are_independent(self):
        a = self.remember(1, probe=probe("Panel?", "Menu A", "open", "not yet checked"))
        b = self.remember(2, probe=probe("Panel?", "Menu A", "ruled_out", "menu lists no panel"))
        self.remember(3, probe=probe("Panel?", "Menu B", "supported", "panel option visible"))
        rows = {r["route"]: r for r in self.recall("critic", "panel")}
        self.assertEqual(set(rows), {"Menu A", "Menu B"})
        self.assertEqual((rows["Menu A"]["status"], rows["Menu A"]["frame_id"]), ("ruled_out", b))
        previous = rows["Menu A"]["previous"]
        self.assertEqual((previous["status"], previous["frame_id"], previous["frame_available"]), ("open", a, True))
        self.assertNotIn("previous", rows["Menu B"])

    def test_repeated_evidence_and_paraphrase_keep_source_of_first_finding(self):
        original = dict(item="Canvas", status="done", evidence="height shows 512")
        first = self.remember(1, checkpoints=[original])
        self.remember(2, checkpoints=[original])
        [same] = self.recall()
        self.assertEqual((same["step"], same["frame_id"]), (1, first))
        latest = self.remember(3, checkpoints=[{**original, "evidence": "512 seen in reopened dialog"}])
        [new] = self.recall()
        self.assertEqual((new["frame_id"], new["first_source"]["frame_id"]), (latest, first))
        self.assertIn(first, self.memory.archive())

    def test_case_sensitive_artifacts_share_search_terms_but_keep_distinct_status(self):
        self.remember(1, checkpoints=[dict(item="Report.ods", status="done", evidence="title matches")])
        self.remember(2, checkpoints=[dict(item="report.ods", status="blocked", evidence="file missing")])
        rows = self.recall("solver", "report.ods")
        self.assertEqual({(r["label"], r["status"]) for r in rows},
                         {("Report.ods", "done"), ("report.ods", "blocked")})

    def test_text_without_png_is_never_exposed_as_available_evidence(self):
        digest = self.remember(1, evidence="The title says draft", png=False)
        [record] = self.recall("critic", "draft")
        self.assertEqual(record["frame_id"], digest)
        self.assertFalse(record["frame_available"])
        self.assertEqual(self.memory.archive(), {})

    def test_archive_eviction_is_bounded_and_preserves_high_value_frame(self):
        key = self.remember(1, probe=probe("save location", "Manage panel", "ruled_out", "missing"))
        with patch.object(module, "MAX_FRAMES", 3), patch.object(module, "MAX_ARCHIVE_BYTES", 250):
            for i in range(2, 21):
                self.remember(i, evidence=f"Opening menu {i}")
            frames = self.memory.archive()
            self.assertIn(key, frames)
            self.assertLessEqual(len(frames), 3)
            self.assertLessEqual(sum(map(len, frames.values())), 250)
            self.assertEqual(frames, {hashlib.sha256(png).hexdigest(): png for png in frames.values()})
            frames.clear()
            self.assertIn(key, self.memory.archive())

    def test_reject_mismatched_image_atomically_and_omit_oversize_image(self):
        digest, _ = frame(1)
        with self.assertRaisesRegex(ValueError, "frame ID"):
            self.memory.record_failure(1, digest, "Menu unavailable", "menu", frame(2)[1])
        self.assertEqual(self.recall(), [])
        with patch.object(module, "MAX_FRAME_BYTES", 1):
            self.remember(1, evidence="Menu found")
        self.assertFalse(self.recall()[0]["frame_available"])

    def test_role_ordering_and_isolated_episode(self):
        self.remember(1, checkpoints=[dict(item="Document", status="pending", evidence="attribute still unknown")])
        self.remember(2, probe=probe("Attribute", "Inspect properties", "open", "properties menu unopened"))
        self.assertEqual(self.recall("planner")[0]["kind"], "probe")
        self.assertEqual(self.recall("critic")[0]["kind"], "checkpoint")
        other = TaskMemory()
        self.assertEqual(other.context("critic", "Document", step=100, frame_id=frame(1)[0])["records"], [])
        self.assertEqual(other.archive(), {})

    def test_returned_context_never_exceeds_real_wire_budget(self):
        # Include non-BMP characters, JSON controls and characters requiring escaping.
        note = ('问🌲"\\\n\t' * 150)
        for i in range(100):
            self.remember(i, evidence=f"{i}{note}", probe=probe(f"问题 {i}", f"路线 {i}", "open", note, note),
                          checkpoints=[dict(item=f"表格 {i}", status="pending", evidence=note)])
        for role, limit in CONTEXT_BYTES.items():
            with self.subTest(role=role):
                result = self.memory.context(role, "表格", step=100, frame_id=frame(99)[0])
                self.assertTrue(result["records"])
                for ascii_only in (False, True):
                    self.assertLessEqual(len(json.dumps(result, ensure_ascii=ascii_only).encode()), limit)
        self.assertLessEqual(len(self.memory.archive()), module.MAX_FRAMES)

    def test_failure_deduplicates_and_arbitrary_future_evidence_is_excluded(self):
        digest, data = frame(1)
        self.memory.record_failure(1, digest, "Returned to same dialog", "Route A", data)
        self.memory.record_failure(1, digest, "Returned to same dialog", "Route A", data)
        self.remember(3, evidence="future evidence")
        [row] = self.recall("planner", step=2)
        self.assertEqual((row["kind"], row["route"], row["status"]), ("failure", "Route A", "failed"))

    def test_event_capacity_is_bounded_by_kind(self):
        for i in range(ENTRY_LIMITS["failure"] + 3):
            self.memory.record_failure(i, frame(i)[0], "not visible", f"route-{i}")
        records = self.recall("planner", "route-0")
        self.assertNotIn("route-0", {r["route"] for r in records})
        self.assertEqual(len(self.memory._entries["failure"]), ENTRY_LIMITS["failure"])

    def test_two_saves_survive_later_undo_without_implying_persistence(self):
        for step, keys in ((3, ["ctrl", "s"]), (7, ["ctrl", "s"]), (8, ["ctrl", "z"])):
            self.memory.record_effect(step, frame(step)[0], dict(kind="hotkey", args={"keys": keys}))
        text = "private input skipped by memory"
        self.memory.record_effect(9, frame(9)[0], dict(kind="type", args={"text": text}))
        actions = self.memory.observed_actions()
        self.assertEqual([(r["label"], r["shortcut"], r["step"]) for r in actions],
                         [("Save", "ctrl+s", 7), ("Undo", "ctrl+z", 8)])
        self.assertEqual(actions[0]["first_step"], 3)
        self.assertTrue(all(r["status"] == "dispatched" and not r["frame_available"] for r in actions))
        self.assertEqual((actions[0]["later_gui_step"], actions[0]["later_gui_kind"]), (9, "type"))
        self.assertNotIn(text, json.dumps(actions) + json.dumps(self.recall("solver")))
        self.assertEqual(self.memory.observed_actions(step=7)[0]["step"], 7)

    def test_receipts_accept_only_acknowledged_shortcut_shapes(self):
        for i, keys in enumerate((["ctrl", "ctrl", "s"], ["ctrl", "alt", "s"], ["s"], ["ctrl", "private"])):
            self.memory.record_effect(i, frame(i)[0], dict(kind="hotkey", args={"keys": keys}))
        self.assertEqual(self.memory.observed_actions(), [])
        digest, data = frame(5)
        self.memory.record_effect(5, digest, dict(kind="press", args={"key": "s", "modifiers": ["command", "shift"]}), data)
        self.memory.record_effect(6, frame(6)[0], dict(kind="hotkey", args={"keys": ["ctrl", "shift", "z"]}))
        save_as, redo = self.memory.observed_actions()
        self.assertEqual((save_as["label"], save_as["frame_id"], save_as["frame_available"]), ("Save As", digest, True))
        self.assertEqual((redo["label"], redo["shortcut"]), ("Redo", "ctrl+shift+z"))
        self.assertEqual(self.memory.archive()[digest], data)
