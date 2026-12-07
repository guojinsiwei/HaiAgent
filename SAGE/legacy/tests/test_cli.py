from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sage.agent import Trace, run
from sage.cli import main
from sage.learning import Policy
from test_agent import Screens, Script, YES


class LearningEntrypointTests(unittest.TestCase):
    def command(self, argv):
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main([str(arg) for arg in argv]), 0)
        return json.loads(output.getvalue())

    def trial(self, root, folder, split, task_id, policy):
        # Background updates leave this fixture visually stationary. Its grader reads
        # the independent count of executed clicks, not the model's completion claim.
        screen = Screens("white")
        reviews = ["Inspect the visible counter.", YES] if policy.stall_limit == 2 else [YES]
        model = Script(["click", "click", "done"], reviews)
        trace = Trace(root / folder)
        outcome = run("increment twice", screen, model, policy=policy, trace=trace,
                      split=split, task_id=task_id, case_version="fixture:v1;seed=7")
        self.assertEqual(outcome.status, "verified")
        grade = trace.directory / "grade.json"
        grade.write_text(json.dumps({"run_id": trace.run_id, "task_id": task_id,
                                     "score": int(len(screen.actions) == 2)}))
        record = self.command(["trial", "--run", trace.directory, "--grade", grade])
        out = root / (folder + ".jsonl")
        out.write_text(json.dumps(record), encoding="utf-8")
        return out

    def test_propose_execute_and_register_using_separate_episodes(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            parent = Policy()
            train = self.trial(root, "training", "train", "counter:1", parent)
            output = self.command(["propose", "--train", train])
            proposed = root / "proposal.json"
            proposed.write_text(json.dumps(output), encoding="utf-8-sig")
            candidate = Policy.load(proposed)
            self.assertEqual(candidate.stall_limit, 3)
            baseline = self.trial(root, "parent", "validation", "counter:2", parent)
            revised = self.trial(root, "new", "validation", "counter:2", candidate)
            published = root / "registered.json"
            verdict = self.command(["promote", "--train", train, "--parent-runs", baseline,
                                    "--candidate-runs", revised, "--out", published])
            self.assertTrue(verdict["approved"])
            self.assertLess(verdict["candidate_tokens"], verdict["parent_tokens"])
            self.assertEqual(Policy.load(published), candidate)
