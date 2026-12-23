"""Synthetic queue tests. No Docker, network, external modules or existing runs."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from roll_repair_queue import create_launch, precheck


class Fault(Exception):
    pass


def write(path, record):
    path.write_text(json.dumps(record), encoding="utf8")


def read(path):
    return json.loads(path.read_bytes())


class Repair(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.job = ["pid", 0, "delta"]
        self.point = dict(id="pid", task="t")
        self.plan = dict(id="frozen", jobs=[self.job, ["pid", 0, "rb"]], points=[self.point],
                         arms=["delta", "rb"], cap=50, turns=32, seconds=7200)
        self.held = False
        self.r = SimpleNamespace(B=root, Fault=Fault, save=write, read=read, redact=str,
                                 now=lambda: "stamp", grade_one=self.grade, run_one=self.run_one,
                                 parent=lambda j: root / "runs" / j[0] / str(j[1]) / j[2],
                                 api=SimpleNamespace(held=lambda: self.held, Client=lambda: object()))
        self.launch = create_launch(self.r, self.plan["id"], "repair")
        self.runs = []
        self.failures = []
        self.grades = []
        delay = patch("roll_repair_queue.time.sleep")
        delay.start()
        self.addCleanup(delay.stop)

    def call(self, job=None):
        return self.launch(job or self.job, self.plan, {"pid": self.point}, {"t": "memory"})

    def stamp(self, d):
        d.mkdir(parents=True)
        write(d / "started.json", dict(plan="frozen", task="t", point="pid", repeat=0, arm=d.parent.name))

    def old(self, n=1):
        d = self.r.parent(self.job) / f"attempt-{n:02d}"
        self.stamp(d)
        return d

    def solve(self, d):
        (d / "workspace.diff").write_bytes(b"patch")
        result = dict(read(d / "started.json"), patch_sha=sha256(b"patch").hexdigest())
        write(d / "solved.json", result)
        return result

    def run_one(self, d, seed, pt, arm, rep, plan, mem, client):
        self.assertIs(plan, self.plan)
        self.assertEqual(seed, self.r.B / "points" / "pid")
        self.assertEqual(mem, "memory" if arm == "rb" else "")
        self.assertFalse(d.exists())
        self.stamp(d)
        self.runs.append(d.name)
        if self.failures and self.failures[0] == "sandbox":
            self.failures.pop(0)
            raise TimeoutError("sandbox timeout")
        client()
        self.assertEqual(read(d / "repair.json")["repair_id"], "repair")
        if self.failures:
            self.held = self.failures.pop(0) == "hold"
            raise Fault("interrupted")
        return self.solve(d)

    def grade(self, d, result):
        self.grades.append(d.name)
        write(d / "official.json", dict(result, score=0, status="graded"))
        return 0

    def test_scored_zero_and_one_untouched(self):
        d = self.old()
        for score in (0, 1):
            write(d / "official.json", dict(self.solve(d), score=score, status="graded"))
            before = {p: p.read_bytes() for p in d.iterdir()}
            self.assertEqual(precheck(self.r, self.plan)["scored"], 1)
            self.assertEqual(self.call(), score)
            self.assertEqual(before, {p: p.read_bytes() for p in d.iterdir()})
        self.assertFalse(self.runs or self.grades)

    def test_two_failures_append_two_only_preserve_ledger(self):
        for n in (1, 2):
            d = self.old(n)
            write(d / "failed.json", {"error": "timeout"})
            write(d / "physical.jsonl", {"uid": str(n), "reserve": 1})
        self.assertEqual(precheck(self.r, self.plan)["retry"], 1)
        self.failures = ["timeout", "timeout"]
        with self.assertRaises(Fault):
            self.call()
        self.assertEqual(self.runs, ["attempt-03", "attempt-04"])
        for n in (1, 2):
            self.assertEqual(read(d.parent / f"attempt-{n:02d}" / "physical.jsonl")["uid"], str(n))
        self.launch = create_launch(self.r, "frozen", "restart")
        with self.assertRaisesRegex(Fault, "exhausted"):
            self.call()
        self.assertEqual(precheck(self.r, self.plan)["exhausted"], 1)
        self.assertEqual(len(self.runs), 2)

    def test_new_uses_fresh_sandbox_and_rb_memory(self):
        self.failures = ["sandbox"]
        self.assertEqual(self.call(self.plan["jobs"][1]), 0)
        self.assertEqual(self.runs, ["attempt-01", "attempt-02"])
        self.assertEqual(self.grades, ["attempt-02"])
        self.assertEqual(precheck(self.r, self.plan)["repair_attempts"], 2)

    def test_hold_stops_retry_and_resume_does_not_reset_count(self):
        self.held = True
        with self.assertRaisesRegex(Fault, "paused"):
            self.call()
        self.assertFalse(self.runs)
        self.held = False
        self.failures = ["hold"]
        with self.assertRaises(Fault):
            self.call()
        self.assertEqual(self.runs, ["attempt-01"])
        self.held = False
        self.assertEqual(self.call(), 0)
        self.assertEqual(self.runs, ["attempt-01", "attempt-02"])

    def test_grade_error_only_regrades(self):
        self.r.grade_one = lambda d, data: self.fail("grader unavailable")
        with self.assertRaisesRegex(AssertionError, "grader unavailable"):
            self.call()
        d = self.r.parent(self.job) / "attempt-01"
        self.assertFalse((d / "failed.json").exists())
        write(d / "grade-error.json", {"reason": "grader unavailable"})
        self.assertEqual(precheck(self.r, self.plan)["grade_only"], 1)
        self.r.grade_one = self.grade
        self.assertEqual(self.call(), 0)
        self.assertEqual(self.runs, ["attempt-01"])

    def test_solved_patch_mismatch_rejected(self):
        d = self.old()
        self.solve(d)
        (d / "workspace.diff").write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "patch mismatch"):
            precheck(self.r, self.plan)

    def test_unknown_and_conflicting_attempts_rejected(self):
        d = self.old()
        with self.assertRaisesRegex(ValueError, "unresolved"):
            precheck(self.r, self.plan)
        self.solve(d)
        write(d / "failed.json", dict(error="unexpected"))
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.call()
        self.assertFalse(self.runs)

    def test_attempt_and_grade_identity_must_match(self):
        d = self.old()
        self.grade(d, self.solve(d))
        for filename in ("started.json", "official.json"):
            path = d / filename
            original = read(path)
            for key in ("plan", "task", "point", "arm", "repeat"):
                write(path, dict(original, **{key: "wrong"}))
                with self.assertRaisesRegex(ValueError, "identity mismatch"):
                    precheck(self.r, self.plan)
            write(path, original)

    def test_foreign_job_or_design_rejected(self):
        self.launch = create_launch(self.r, "wrong", "repair")
        with self.assertRaisesRegex(ValueError, "design mismatch"):
            self.call()
        self.stamp(self.r.parent(["pid", 2, "delta"]) / "attempt-01")
        with self.assertRaisesRegex(ValueError, "outside design"):
            precheck(self.r, self.plan)


if __name__ == "__main__":
    unittest.main()
