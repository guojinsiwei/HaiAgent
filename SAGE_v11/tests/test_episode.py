import json
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
import unittest

from PIL import Image
from sage11 import Graph, Reply, Settings, run
from sage11.context import checkpoint_index
from sage11.roles import role_instructions


class Desktop:
    def __init__(self):
        self.actions = []

    def execute(self, action):
        self.actions.append(action)

    def observe(self):
        stream = BytesIO()
        Image.new("RGB", (80, 60), (len(self.actions) * 15, 40, 10)).save(stream, "PNG")
        return stream.getvalue()


class Script:
    """Same GUI actions in both arms; review may request the actual earlier image."""
    def __init__(self, mode):
        self.mode = mode
        self.requests = []
        self.n = 0
        self.saved_frame = None

    def complete(self, role, state, images):
        self.requests.append((role, deepcopy(state), list(images)))
        if role == "converter":
            value = {"obligations": ["save the document"], "constraints": []}
        elif role == "planner":
            return Reply("Save, inspect the format, then verify the document.", 2, 1)
        elif role == "solver":
            self.n += 1
            if self.n == 1:
                value = {"kind": "hotkey", "args": {"keys": ["ctrl", "s"]}}
            elif self.n <= 10:
                value = {"kind": "click", "args": {"x": self.n, "y": 2}}
            else:
                value = {"kind": "done", "args": {"answer": "saved"}}
        elif role == "monitor":
            frame = sha256(images[0][1]).hexdigest()
            value = {"progress": True, "replan": False, "evidence": "observed format changes"}
            if self.n == 1:
                self.saved_frame = frame
                value["checkpoints"] = [{"item": "document", "status": "pending", "evidence": "format visible"}]
                if self.mode == "semantic":
                    value["probe"] = {"question": "Which format?", "route": "inspect title",
                                      "outcome": "open", "observation": "title omits suffix",
                                      "next_check": "inspect the format dialog"}
            if self.n == 2 and self.mode == "semantic":
                value["probe"] = {"outcome": "unsupported optional note"}
        elif state["phase"] == "criteria":
            value = {"criteria": [{"requirement": "save", "target": "document", "check": "inspect content"}]}
        elif len(images) == 1 and self.saved_frame in state["available_frames"]:
            value = {"inspect": self.saved_frame}
        else:
            inspected = len(images) == 2
            value = {"accept": inspected, "evidence": "fixture image inspection", "checks": [
                {"criterion": 0, "satisfied": inspected, "evidence": "fixture observation",
                 "frames": state["observed_frame_ids"]}]}
        return Reply(json.dumps(value), 3, 2)


class EpisodeTests(unittest.TestCase):
    def exercise(self, mode, runner=run, settings_type=Settings, graph_type=Graph):
        model, desktop = Script(mode), Desktop()
        settings = settings_type(memory_mode=mode) if runner is run else settings_type()
        outcome = runner("save the document", desktop, model, settings=settings,
                         graph=graph_type(recover=("monitor", "solver")))
        return model, desktop, outcome

    def test_distant_evidence_is_inspected_only_after_critic_requests_pixels(self):
        old, old_env, old_result = self.exercise("v4")
        new, new_env, new_result = self.exercise("semantic")
        self.assertEqual(old_result.status, "unverified")
        self.assertEqual(new_result.status, "verified")
        self.assertEqual([(a.kind, a.args) for a in old_env.actions], [(a.kind, a.args) for a in new_env.actions])
        reviews = [(state, images) for role, state, images in new.requests
                   if role == "critic" and state["phase"] == "review"]
        first, second = reviews
        self.assertNotIn(new.saved_frame, first[0]["observed_frame_ids"])
        self.assertIn(new.saved_frame, {a["frame_id"] for a in first[0]["observed_actions"]})
        self.assertIn(new.saved_frame, first[0]["available_frames"])
        self.assertIn(new.saved_frame, second[0]["observed_frame_ids"])
        self.assertEqual(sha256(second[1][0][1]).hexdigest(), new.saved_frame)
        for role, state, images in new.requests:
            if role == "critic" and state["phase"] == "criteria":
                self.assertEqual(set(state), {"phase", "mode", "original_task"})
                self.assertFalse(images)
        solver_packets = [s for r, s, _ in new.requests if r == "solver"]
        self.assertTrue(any(row["kind"] == "probe" for s in solver_packets
                            for row in s["episode_memory"]["records"]))
        self.assertNotIn("unsupported optional note", json.dumps(solver_packets))
        self.assertEqual(new_result.project_calls, len(new.requests))
        self.assertEqual(new_result.repair_calls, 0)

    def test_control_reproduces_v4_role_states_and_frames(self):
        baseline = Path(__file__).resolve().parents[2] / "releases/SAGE_v4/src"
        sys.path.insert(0, str(baseline))
        try:
            import sage3
            from sage3.roles import INSTRUCTIONS
            self.assertTrue(Path(sage3.__file__).resolve().is_relative_to(baseline))
            orig, _, original_result = self.exercise("v4", sage3.run, sage3.Settings, sage3.Graph)
        finally:
            sys.path.pop(0)
        control, _, result = self.exercise("v4")
        self.assertEqual(control.requests, orig.requests)
        self.assertEqual(result.status, original_result.status)
        for role, state, _ in control.requests:
            self.assertEqual(role_instructions(role, state, "v4"), INSTRUCTIONS[role])

    def test_planner_can_distinguish_two_routes_after_navigation(self):
        class RouteScript(Script):
            def complete(self, role, state, images):
                if role == "monitor":
                    note = {"progress": True, "replan": self.n == 10, "evidence": "document visible"}
                    if self.n in (1, 2):
                        note["probe"] = {"question": "Where is the output format?",
                                         "route": "Title bar" if self.n == 1 else "Export dialog",
                                         "outcome": "ruled_out" if self.n == 1 else "open",
                                         "observation": "title omits suffix" if self.n == 1 else "format list hidden",
                                         "next_check": "" if self.n == 1 else "open the format list"}
                    return Reply(json.dumps(note), 3, 2)
                return super().complete(role, state, images)

        model = RouteScript("semantic")
        run("find the document output format", Desktop(), model)
        planning = [s for r, s, _ in model.requests if r == "planner"]
        self.assertEqual(len(planning), 2)
        routes = {row["route"]: row for row in planning[1]["episode_memory"]["records"]
                  if row["kind"] == "probe"}
        self.assertEqual(routes["Title bar"]["status"], "ruled_out")
        self.assertEqual(routes["Export dialog"]["prior_next_check"], "open the format list")
        self.assertNotIn("next_check", routes["Export dialog"])
        self.assertEqual(routes["Title bar"]["step"], 1)

    def test_compact_index_has_a_hard_bound_and_reports_omissions(self):
        points = [{"item": str(i) + "图" * (1 + i % 50), "status": "pending"} for i in range(128)]
        directory = checkpoint_index(points)
        self.assertLessEqual(len(json.dumps(directory)), 2048)
        self.assertGreater(directory["omitted"], 0)
        self.assertEqual(len(directory["pending"]) + directory["omitted"], len(points))
        self.assertTrue(set(directory["pending"]).issubset({p["item"] for p in points}))
