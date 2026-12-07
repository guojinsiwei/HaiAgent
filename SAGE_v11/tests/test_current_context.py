import json
import unittest
from hashlib import sha256

from sage11.context import with_memory
from sage11.memory import CONTEXT_BYTES, TaskMemory
from sage11.roles import valid_probe


def frame_id(step):
    return sha256(str(step).encode()).hexdigest()


def point(item, status, evidence):
    return {"item": item, "status": status, "evidence": evidence}


def probe(question, check):
    return {"question": question, "route": "properties", "outcome": "open",
            "observation": "details hidden", "next_check": check}


class CurrentContextTests(unittest.TestCase):
    def test_only_a_route_in_the_visible_monitor_packet_can_be_continued(self):
        memory = TaskMemory()
        first = probe("Which format?", "Inspect suffix.")
        alt = {**first, "route": "title"}
        memory.record_monitor(1, frame_id(1), {"probe": first})
        memory.record_monitor(2, frame_id(2), {"probe": alt})
        packet = with_memory("monitor", {}, memory, step=2, frame_id=frame_id(2))
        found = {r["route"]: r for r in packet["episode_memory"]["records"]}
        update = {**first, "question": "What format is this?", "route": "inspect properties",
                  "continues": found["properties"]["route_ref"], "outcome": "supported"}
        self.assertTrue(valid_probe(update))
        self.assertFalse(valid_probe({**update, "continues": []}))
        self.assertIsNone(memory.bind_probe(update, {"episode_memory": {"records": [found["title"]]}}))
        self.assertIsNone(TaskMemory().bind_probe(update, packet))
        normalized = memory.bind_probe(update, packet)
        self.assertEqual((normalized["question"], normalized["route"]), (first["question"], first["route"]))
        memory.record_monitor(3, frame_id(3), {"probe": normalized})
        visible = with_memory("monitor", {}, memory, step=3, frame_id=frame_id(3))
        new = {r["route"]: r for r in visible["episode_memory"]["records"]}
        self.assertEqual((new["properties"]["status"], new["properties"]["previous"]["status"]),
                         ("supported", "open"))
        self.assertEqual(new["properties"]["route_ref"], found["properties"]["route_ref"])
        self.assertEqual(new["title"]["status"], "open")

    def test_prior_probe_is_dated_and_current_check_retained(self):
        memory = TaskMemory()
        old = point("Measure dimensions", "pending", "inspect properties")
        memory.record_monitor(3, frame_id(3), {"checkpoints": [old], "probe": probe("Dimensions?", "Check width.")})
        done = point("Slide size", "done", "Width and height read 18 and 22")
        pending = point("Saved file", "pending", "The format prompt is open")
        latest = {"checkpoints": [done, pending], "evidence": "size verified",
                  "probe": probe("Saved?", "Inspect format prompt.")}
        memory.record_monitor(7, frame_id(7), latest)
        state = {"monitor": latest, "checkpoints": [old, done, pending], "plan": "review dimensions"}
        for role in ("solver", "planner"):
            result = with_memory(role, state, memory, step=7, frame_id=frame_id(7))
            index = result["checkpoint_index"]
            self.assertEqual(index["pending"], ["Saved file"])
            self.assertEqual(index["earlier_reports"]["pending"], ["Measure dimensions"])
            packet = result["episode_memory"]
            rows = {r["label"]:r for r in packet["records"]}
            self.assertEqual(rows["Saved?"]["next_check"], "Inspect format prompt.")
            self.assertEqual(rows["Dimensions?"]["prior_next_check"], "Check width.")
            self.assertNotIn("next_check", rows["Dimensions?"])
            self.assertEqual(packet["current_evidence"]["frame_id"], frame_id(7))
            self.assertEqual(packet["current_evidence"]["pending"]["Saved file"], pending["evidence"])
            self.assertLessEqual(len(json.dumps(packet)), CONTEXT_BYTES[role])

    def test_refresh_and_repeated_frame_keep_exact_source(self):
        memory = TaskMemory()
        only = point("Check Report.ods", "pending", "file closed")
        monitor = {"checkpoints": [only], "probe": probe("Saved?", "Open file.")}
        memory.record_monitor(4, frame_id(4), monitor)
        memory.record_monitor(5, frame_id(5), monitor)
        state = {"monitor": monitor, "checkpoints": [only]}
        packet = with_memory("solver", state, memory, step=5, frame_id=frame_id(5))
        current = next(r for r in packet["episode_memory"]["records"] if r["kind"] == "probe")
        self.assertEqual(current["frame_id"], frame_id(4))
        self.assertEqual(current["next_check"], "Open file.")
        for step, digest in [(6, frame_id(5)), (5, frame_id(6))]:
            with self.subTest(step=step, frame=digest):
                delayed = with_memory("planner", state, memory, step=step, frame_id=digest)
                self.assertEqual(delayed["checkpoint_index"]["earlier_reports"]["pending"], ["Check Report.ods"])
                self.assertEqual(delayed["monitor"], {})
                self.assertEqual(delayed["previous_monitor"]["frame_id"], frame_id(5))
                row = next(r for r in delayed["episode_memory"]["records"] if r["kind"] == "probe")
                self.assertNotIn("next_check", row)
                self.assertEqual(row["prior_next_check"], "Open file.")

    def test_monitor_with_no_probe_cannot_renew_an_old_instruction(self):
        memory = TaskMemory()
        memory.record_monitor(3, frame_id(3), {"probe": probe("Saved?", "Inspect dialog.")})
        latest = {"progress": True, "replan": False, "evidence": "Dialog closed."}
        memory.record_monitor(4, frame_id(4), latest)
        state = with_memory("solver", {"monitor": latest}, memory, step=4, frame_id=frame_id(4))
        self.assertEqual(state["monitor"], latest)
        row = next(r for r in state["episode_memory"]["records"] if r["kind"] == "probe")
        self.assertEqual(row["prior_next_check"], "Inspect dialog.")
        self.assertNotIn("next_check", row)
