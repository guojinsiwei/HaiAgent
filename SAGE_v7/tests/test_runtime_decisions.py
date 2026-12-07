import json
import unittest
from tempfile import TemporaryDirectory
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from PIL import Image
from sage7 import Reply, Settings, Trace, run
from sage7.maintenance import RepairPolicy


WAIT = '{"kind":"wait","args":{"seconds":1}}'
DONE = '{"kind":"done","args":{"answer":"saved"}}'
CLICK = '{"kind":"click","args":{"x":1,"y":1}}'
BLOCKED = '{"kind":"blocked","args":{"reason":"required account unavailable"}}'


class Desktop:
    def __init__(self, *, changing=False):
        self.changing = changing
        self.actions = []

    def observe(self):
        surface = 255 * (len(self.actions) % 2) if self.changing else 0
        buffer = BytesIO()
        Image.new("L", (32, 32), surface).save(buffer, "PNG")
        return buffer.getvalue()

    def execute(self, action):
        self.actions.append(action.kind)


class TestModel:
    __test__ = False

    def __init__(self, actions, checkpoints, *, accept=True):
        self.actions = iter(actions)
        self.checkpoints = checkpoints
        self.accept = accept
        self.requests = []

    def complete(self, role, state, images):
        self.requests.append((role, state, images))
        if role == "solver":
            return Reply(next(self.actions), 3, 2)
        if role == "planner":
            return Reply("Inspect the requested setting.", 3, 2)
        if role == "converter":
            value = dict(obligations=["Inspect setting"], constraints=[])
        elif role == "monitor":
            value = dict(progress=False, replan=False, evidence="Observed", checkpoints=self.checkpoints)
        elif role == "critic" and state["phase"] == "criteria":
            value = dict(criteria=[dict(requirement="save", target="file", check="inspect the file")])
        else:
            value = dict(accept=self.accept, evidence="inspected",
                         checks=[dict(criterion=0, satisfied=self.accept, evidence="inspected",
                                      frames=[state["current_frame_id"]])])
        return Reply(json.dumps(value), 3, 2)


def point(status):
    return dict(item="File", status=status, evidence="visible file")


class RuntimeDecisionTests(unittest.TestCase):
    def test_solver_sees_budget_after_model_calls_and_gui_dispatch(self):
        model = TestModel([CLICK, DONE], [])
        result = run("inspect", Desktop(), model, settings=Settings(max_actions=5, max_calls=12))
        budgets = [s["remaining_budget"] for r, s, _ in model.requests if r == "solver"]
        self.assertEqual(result.status, "verified")
        self.assertEqual([b["gui_actions_left"] for b in budgets], [5, 4])
        self.assertEqual([b["project_calls_left_including_this_request"] for b in budgets], [10, 8])

    def test_role_and_action_repairs_share_the_same_quota(self):
        class Model(TestModel):
            def complete(self, role, state, images):
                contract = '{"obligations":["inspect"],"constraints":[]}'
                if role == "converter":
                    return Reply("```json\n" + contract, 3, 2)
                if role == "repair":
                    return Reply(contract, 3, 2)
                return super().complete(role, state, images)

        with TemporaryDirectory() as root:
            result = run("inspect", Desktop(), Model(["pyautogui.click(", "{"], []),
                         trace=Trace(Path(root) / "case"), repair=RepairPolicy(calls_per_episode=1))
        self.assertEqual((result.status, result.repair_calls, result.repaired_role_replies, result.actions),
                         ("protocol_error", 1, 1, 0))

    def test_terminal_check_preserves_claim_and_requires_independent_critic(self):
        for claim, marker, mode, outcome in (
            (DONE, "done", "completion", "verified"),
            (BLOCKED, "blocked", "infeasibility", "infeasible"),
        ):
            with self.subTest(mode=mode):
                model = TestModel([WAIT] * 4 + [claim], [point(marker)])
                desktop = Desktop()
                result = run("inspect setting", desktop, model)
                self.assertEqual((result.status, desktop.actions), (outcome, ["wait"] * 3))
                reviewer = [(s, images) for r, s, images in model.requests if r == "critic"]
                self.assertEqual([s["phase"] for s, _ in reviewer], ["criteria", "review"])
                review, [(label, png)] = reviewer[-1]
                self.assertEqual(review["mode"], mode)
                self.assertEqual(review["current_frame_id"], sha256(png).hexdigest())
                self.assertIn(review["current_frame_id"], label)
                self.assertEqual(result.project_calls, len(model.requests))
                self.assertEqual(result.project_tokens, 5 * len(model.requests))

    def test_pending_absent_or_visibly_changing_evidence_allows_wait(self):
        for points, changing in (([point("pending")], False), ([], False), ([point("done")], True)):
            with self.subTest(points=points, changing=changing):
                desktop = Desktop(changing=changing)
                result = run("inspect", desktop, TestModel([WAIT] * 5 + [DONE], points))
                self.assertEqual((result.status, desktop.actions), ("verified", ["wait"] * 5))

    def test_confirmed_stall_does_not_set_answer_or_mint_a_critic_verdict(self):
        model = TestModel([WAIT] * 5, [point("done")])
        result = run("inspect", Desktop(), model)
        self.assertEqual((result.status, result.actions), ("stalled", 3))
        self.assertIsNone(result.answer)
        self.assertNotIn("critic", result.role_calls)

    def test_refused_wait_discards_queued_click(self):
        compound = "time.sleep(1)\npyautogui.click(1, 1)"
        desktop = Desktop()
        result = run("inspect", desktop, TestModel([WAIT] * 3 + [compound, DONE], [point("done")]))
        self.assertEqual((result.status, desktop.actions), ("verified", ["wait"] * 3))

    def test_long_wait_sequence_returns_to_monitor(self):
        desktop = Desktop()
        model = TestModel(["\n".join(["time.sleep(1)"] * 5), WAIT, DONE], [point("done")])
        result = run("inspect", desktop, model)
        self.assertEqual((result.status, desktop.actions), ("verified", ["wait"] * 3))
        self.assertGreaterEqual(result.role_calls["monitor"], 1)

    def test_ordinary_gui_action_remains_available_after_waits(self):
        desktop = Desktop()
        result = run("inspect", desktop, TestModel([WAIT] * 4 + [CLICK, WAIT, DONE], [point("done")]))
        self.assertEqual((result.status, desktop.actions), ("verified", ["wait"] * 3 + ["click", "wait"]))

    def test_json_retry_only_follows_invalid_action_representation(self):
        model = TestModel([WAIT] * 3 + ["???", WAIT, DONE], [point("done")])
        result = run("inspect", Desktop(), model)
        self.assertEqual(result.status, "verified")
        retries = [state.get("_action_format_retry", False) for role, state, _ in model.requests
                   if role == "solver"]
        self.assertEqual(retries, [False, False, False, False, True, False])

    def test_stall_recovery_does_not_bypass_existing_action_budget(self):
        desktop = Desktop()
        result = run("inspect", desktop, TestModel([WAIT] * 3, [point("done")]), settings=Settings(max_actions=2))
        self.assertEqual((result.status, desktop.actions), ("action_limit", ["wait", "wait"]))

    def test_format_retry_requires_exactly_one_valid_json_action(self):
        for invalid in (CLICK + "\n" + DONE, "I intend to click: " + CLICK, "pyautogui.click(1,1)",
                        '{"kind":"done","kind":"click","args":{"x":1,"y":1}}'):
            with self.subTest(invalid=invalid):
                desktop = Desktop()
                result = run("inspect", desktop, TestModel(["???", invalid], []))
                self.assertEqual((result.status, desktop.actions), ("protocol_error", []))

    def test_historical_italic_font_wait_witness(self):
        evidence = (Path(__file__).resolve().parents[2] / "SAGE_v6" / "runs"
                    / "audit-repair-20261126" / "evidence.json")
        source = json.loads(evidence.read_text(encoding="utf-8-sig"))
        task_id = "e246f6d8-78d7-44ac-b668-fcf47946cb50"
        events = next(r for r in source["regressions"] if r["task"] == task_id)["v5"]["events"]
        # Replay the recorded decisions. Source includes hashes and visual-change
        # flags, so provide a static fixture image for this no-change sequence.
        dispatched = []
        observations = []
        for entry in events:
            if entry["event"] == "request" and entry["role"] == "solver":
                observations = entry["state"]["recent"]
            elif entry["event"] == "dispatch":
                dispatched.append(entry["action"])
        self.assertTrue(all(row["action"]["kind"] == "wait" and not row["visual_change"]
                            for row in observations[-3:]))
        self.assertEqual(len(observations[-3:]), 3)
        self.assertTrue(all(action["kind"] == "wait" for action in dispatched[-4:]))
        monitor_text = next(entry["text"] for entry in reversed(events)
                            if entry["event"] == "reply" and entry["role"] == "monitor")
        checkpoints = [dict(item=p["id"], status=p["status"], evidence=p["evidence"])
                       for p in json.loads(monitor_text)["checkpoints"]]
        self.assertEqual([p["status"] for p in checkpoints], ["done"])
        actions = [json.dumps(action) for action in dispatched[-4:]]
        # Use a synthetic fifth reply to check behavior after the blocked fourth
        # wait. The original run has no model response to the new prompt.
        result = run("inspect", Desktop(), TestModel(actions + [WAIT], checkpoints))
        self.assertEqual((result.status, result.actions, result.answer), ("stalled", 3, None))
