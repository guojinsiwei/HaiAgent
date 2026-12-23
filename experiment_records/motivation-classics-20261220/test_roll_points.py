"""Offline fixtures. Shell commands are inert data throughout these tests."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from roll_points import candidates


READ = ("sed -n '1,20p' project/code.py", "source", 0)
ERROR = ("python example.py", 'Traceback (most recent call last):\n  File "/testbed/project/code.py"\nValueError: invalid index', 1)
EDIT = ("sed -i 's/old/new/' project/code.py", "", 0)
FAIL = ("python -m pytest tests/test_case.py | tail", "FAILED tests/test_case.py::test_a - AssertionError: unexpected value", 0)
REREAD = ("cat project/code.py", "\n".join(f"def a_very_specific_function_{i}():" for i in range(20)), 0)


def stream(steps):
    ordinal = 0
    for i, step in enumerate(steps):
        if step is None:
            yield dict(type="model", index=i, response="missing action")
            continue
        command, output, rc = step
        ordinal += 1
        yield dict(type="model", index=i, response=f"CHECK: investigate\n```bash\n{command}\n```")
        yield dict(type="tool", index=i, ordinal=ordinal, command=command, output=output, returncode=rc)


class TestRollPoints(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, steps, task="lib__repo-1", base="runs/fixed", events=None):
        path = self.root / base / task / "attempt-01" / "events.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        records = stream(steps) if events is None else events
        path.write_bytes(b"".join((json.dumps(r) + "\n").encode() for r in records))
        return path

    def test_last_tool_inclusive_and_no_future_dependency(self):
        f = self.write([READ, None, ERROR, READ, READ, ERROR])
        rows = candidates(self.root)
        self.assertEqual(len(rows), 1)
        p = rows[0]
        self.assertEqual((p["cut"], p["tools"], p["kind"], p["evidence"]), (5, 5, "repeat_failure", [2, 5]))
        self.assertEqual(p["prefix_sha256"], hashlib.sha256(f.read_bytes()).hexdigest())
        self.assertEqual(self.root / p["source"], f)
        with f.open("ab") as out:
            out.write(b'{"score":1}\nnot json\n')
        self.assertEqual(candidates(self.root), rows)

    def test_too_early_no_stall_or_past_limit(self):
        for steps in ([READ, ERROR, READ, ERROR], [READ] * 20, [READ] * 29 + [ERROR, ERROR]):
            self.write(steps)
            self.assertEqual(candidates(self.root), [])

    def test_protocol_and_environment_are_not_evidence(self):
        for bad in ("ModuleNotFoundError: No module named 'pytest'", "command not found", "syntax error near token"):
            self.write([READ] * 6 + [("python probe.py", ERROR[1] + "\n" + bad, 1)] * 2)
            self.assertFalse(candidates(self.root))
        self.write([None] * 6 + [READ] * 3 + [ERROR, ERROR])
        self.assertFalse(candidates(self.root))

    def test_submissions_and_nonvanilla_events_stop_scan(self):
        self.write([READ] * 5 + [("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT", "", 0), ERROR, ERROR])
        self.assertFalse(candidates(self.root))
        for field, value in (("type", "refusal"), ("ordinal", 9), ("command", "other command")):
            rows = list(stream([READ] * 4 + [ERROR, ERROR]))
            rows[3][field] = value
            self.write([], events=rows)
            self.assertFalse(candidates(self.root))

    def test_failed_validation_even_with_pipeline_zero_status(self):
        self.write([READ] * 3 + [EDIT, FAIL])
        point, = candidates(self.root)
        self.assertEqual((point["kind"], point["evidence"]), ("failed_test", [3, 4]))
        self.write([READ] * 3 + [EDIT, ERROR])
        self.assertEqual(candidates(self.root)[0]["kind"], "failed_check")
        self.write([READ] * 5 + [EDIT, ("python -m pytest", "1 passed", 0)])
        self.assertFalse(candidates(self.root))

    def test_read_overlap_requires_multiple_revisits_or_prolonged_investigation(self):
        self.write([READ, REREAD, READ, READ, REREAD])
        self.assertFalse(candidates(self.root))
        self.write([READ, REREAD, READ, READ, REREAD, REREAD])
        self.assertEqual(candidates(self.root)[0]["kind"], "revisit")
        self.write([READ, REREAD, READ, READ, REREAD, EDIT, REREAD])
        self.assertFalse(candidates(self.root))

    def test_source_allowlist_and_task_first_order(self):
        self.write([READ] * 3 + [ERROR, ERROR])
        self.write([READ] * 3 + [ERROR, ERROR], task="lib__repo-2")
        self.write([REREAD] * 8, base="runs/ead")
        self.write([READ] * 3 + [EDIT, FAIL], base="fourtemp-20261221/full/high")
        for base in ("runs/rb", "fourtemp-20261221/full/delta", "runs/source"):
            self.write([REREAD] * 8, task="lib__repo-2", base=base)
        self.write([REREAD] * 8, task="unrelated__project-1", base="runs/ead")
        rows = candidates(self.root)
        self.assertEqual([x["task"] for x in rows], ["lib__repo-1", "lib__repo-2", "lib__repo-1"])
        self.assertTrue(rows[0]["source"].startswith("runs/fixed/"))
        self.assertTrue(rows[2]["source"].startswith("runs/ead/"))


if __name__ == "__main__":
    unittest.main()
