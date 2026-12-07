from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from sage.agent import Limits, Trace, run
from sage.learning import Policy
from sage.types import Action, Reply, Usage


def frame(color):
    stream = BytesIO()
    Image.new("RGB", (128, 64), color).save(stream, "PNG")
    return stream.getvalue()


class Screens:
    def __init__(self, *colors):
        self.images = [frame(c) for c in colors]
        self.actions = []

    def observe(self):
        return self.images[min(len(self.actions), len(self.images) - 1)]

    def execute(self, action):
        self.actions.append(action)


class Script:
    model = "test-double"

    def __init__(self, actions, reviews=(), usage=Usage(50, 5)):
        self.actions, self.reviews = iter(actions), iter(reviews)
        self.usage, self.requests = usage, []

    def predict(self, goal, screenshot, context, *, max_tokens):
        self.requests.append(("solver", context))
        return Reply(next(self.actions), self.usage)

    def review(self, prompt, screenshot, *, max_tokens):
        self.requests.append(("review", prompt))
        return Reply(next(self.reviews), self.usage)

    def review_evidence(self, prompt, current, prior, *, max_tokens):
        self.requests.append(("evidence", (current, prior)))
        return Reply(next(self.reviews), self.usage)

    def action(self, raw, screenshot):
        if raw == "done":
            return Action("done", {"answer": "green"})
        if raw == "click":
            return Action("click", {"x": 3, "y": 4})
        raise ValueError("malformed")


YES = '{"accept": true, "evidence": "green status is visible"}'
NO = '{"accept": false, "evidence": "the status still reads pending"}'


class EpisodeTests(unittest.TestCase):
    def test_success_uses_only_one_solver_call_per_decision_and_a_final_review(self):
        model = Script(["click", "click", "done"], [YES])
        result = run("make it green", Screens("white", "red", "green"), model)
        self.assertEqual((result.status, result.actions, result.calls, result.tokens), ("verified", 2, 4, 220))
        self.assertEqual([r for r, _ in model.requests], ["solver", "solver", "solver", "review"])

    def test_stall_replans_and_preserves_recent_observations(self):
        model = Script(["click", "click", "done"], ["Use menu; expect green status.", YES])
        result = run("change status", Screens("red"), model)
        self.assertEqual(result.status, "verified")
        self.assertEqual(result.decisions[-1], {"stalled_steps": 2, "feedback": "unchanged", "action": "plan"})
        context = json.loads(model.requests[-2][1])
        self.assertIn("menu", context["route"])
        self.assertEqual(len(context["recent"]), 2)

    def test_revisit_branch_is_exercised_in_the_runtime(self):
        model = Script(["click", "click", "done"], ["Change tab.", YES])
        result = run("finish", Screens("white", "red", "white"), model, policy=Policy(replan_on_revisit=True))
        self.assertEqual(result.decisions[-1], {"stalled_steps": 1, "feedback": "revisit", "action": "plan"})

    def test_request_only_the_selected_historical_frame(self):
        model = Script(["click", "done"], ['{"inspect":"F0"}', YES])
        screens = Screens("white", "green")
        result = run("compare previous and current labels", screens, model)
        self.assertEqual(result.status, "verified")
        self.assertEqual(model.requests[-1], ("evidence", (screens.images[1], screens.images[0])))

    def test_fabricated_frame_or_empty_verdict_cannot_pass(self):
        for verdict in ('{"inspect":"F98"}', '{"accept":true,"evidence":""}'):
            with self.subTest(verdict=verdict):
                result = run("finish", Screens("white"), Script(["done", "done"], [verdict]))
                self.assertEqual((result.status, result.calls), ("unverified", 3))
                self.assertIsNone(result.answer)

    def test_empty_verdict_can_recover_on_the_completed_screen(self):
        env = Screens("green")
        model = Script(["done"], ["", YES])
        result = run("confirm the green status", env, model)
        self.assertEqual((result.status, result.calls, result.tokens), ("verified", 3, 165))
        self.assertEqual(env.actions, [])

    def test_missing_verdict_budget_is_shared_across_the_episode(self):
        model = Script(["done", "click", "done", "click", "done"], ["", "", "", YES])
        result = run("edit the document and save it", Screens("red", "white", "green"), model)
        self.assertEqual((result.status, result.actions, result.calls, result.tokens),
                         ("verified", 2, 9, 495))
        self.assertIn("GUI action", json.loads(model.requests[3][1])["unfinished"])

    def test_partial_completion_feedback_survives_navigation(self):
        no_edits = '{"accept":false,"evidence":"Only the open file is visible. Edit and save the changes."}'
        model = Script(["done", "click", "click", "done"], [no_edits, YES])
        result = run("open the file and make the requested changes", Screens("red", "gray", "green"), model)
        self.assertEqual((result.status, result.actions, result.calls), ("verified", 2, 6))
        for _, context in model.requests[2:5]:
            self.assertIn("Edit and save", json.loads(context)["unfinished"])

    def test_verifier_repair_obeys_request_and_observed_token_limits(self):
        for limits, status in ((Limits(max_calls=2), "call_limit"), (Limits(stop_at_tokens=110), "token_limit")):
            with self.subTest(status=status):
                result = run("confirm the green status", Screens("green"), Script(["done"], [""]),
                             limits=limits)
                self.assertEqual((result.status, result.calls, result.tokens), (status, 2, 110))
                self.assertIsNone(result.answer)

    def test_rejected_completion_ends_without_replaying_verifier(self):
        result = run("finish", Screens("white"), Script(["done", "done"], [NO]))
        self.assertEqual((result.status, result.calls, result.answer), ("unverified", 3, None))

    def test_malformed_actions_are_counted_and_not_dispatched(self):
        env = Screens("white")
        model = Script(["malformed", "malformed"])
        result = run("finish", env, model)
        self.assertEqual((result.status, result.tokens, env.actions), ("protocol_error", 110, []))
        self.assertIn("malformed", json.loads(model.requests[-1][1])["feedback"])

    def test_call_or_token_limit_cannot_be_bypassed_by_completion(self):
        for limits, status in ((Limits(max_calls=1), "call_limit"), (Limits(stop_at_tokens=5), "token_limit")):
            result = run("finish", Screens("white"), Script(["done"]), limits=limits)
            self.assertEqual((result.status, result.calls, result.answer), (status, 1, None))

    def test_unknown_usage_and_transport_failures_do_not_trigger_retries(self):
        model = Script(["click"], usage=Usage(None, 3))
        result = run("finish", Screens("white"), model, limits=Limits(stop_at_tokens=500))
        self.assertEqual((result.status, result.calls, result.tokens), ("usage_unknown", 1, None))
        model = Script([])
        result = run("finish", Screens("white"), model)
        self.assertEqual((result.status, result.calls, result.tokens), ("model_error", 1, None))

    def test_uncertain_gui_dispatch_keeps_evidence_and_is_not_replayed(self):
        class Interrupted(Screens):
            def execute(self, action):
                super().execute(action)
                raise TimeoutError("GUI acknowledgement lost")

        with TemporaryDirectory() as scratch:
            trace = Trace(Path(scratch) / "trial")
            env = Interrupted("white")
            result = run("click", env, Script(["click"]), trace=trace)
            self.assertEqual((result.status, len(env.actions)), ("execution_error", 1))
            data = json.loads((trace.directory / "result.json").read_text())
            self.assertIsNone(data["score"])
            events = (trace.directory / "events.jsonl").read_text()
            self.assertIn('"dispatch"', events)
            self.assertNotIn('"effect"', events)
            with self.assertRaises(FileExistsError):
                Trace(trace.directory)
