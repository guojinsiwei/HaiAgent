import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from delta2_evo.datasets.grading import grade, output_issues, verify_output
from delta2_evo.deployment.regrade import select_patch


COLLISION = """Checking patch tests/test_errors.py...
error: tests/test_errors.py: already exists in working directory
PASSED tests/test_errors.py::test_round_trip
2 passed in 0.03s
  File "/env/lib/python3.8/site-packages/pytest_snail/plugin.py", line 60, in pytest_unconfigure
AssertionError: plugin is not registered
"""


def new_file(path, mode="100644"):
    return (f"diff --git a/{path} b/{path}\nnew file mode {mode}\nindex 0000000..4a64e88\n"
            f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1 @@\n+pass\n").encode()


class GraderTest(unittest.TestCase):
    def test_interrupted(self):
        for text in ('', '... [ 95%]\n/eval.sh: line 35: 106 Killed   pytest -n0',
                     'PASSED test_one.py::test_ok\n/eval.sh: line 4: 22 Killed pytest',
                     'INTERNALERROR> OSError: ...\n1 passed'):
            with self.assertRaises(RuntimeError):
                verify_output(text)

    def test_completed(self):
        verify_output('===== 1 failed, 23 passed in 5s =====')
        verify_output('FAILED test_abc.py::test_b\n1 failed')
        verify_output('PASSED test_abc.py::test_b')

    def test_invalid_patch_even_when_model_tests_passed(self):
        self.assertEqual(output_issues(COLLISION), ["test_patch_conflict", "pytest_snail_teardown"])
        with self.assertRaisesRegex(RuntimeError, "test_patch_conflict"):
            verify_output(COLLISION)
        with self.assertRaisesRegex(RuntimeError, "pytest_snail_teardown"):
            verify_output(COLLISION.split('PASSED', 1)[1])

    def test_diagnostic_filter_only_omits_new_test_files(self):
        src = new_file("project/test_parser.py")
        test = new_file("tests/test_parser.py")
        nested = new_file("tests/sub/parser_test.py")
        other = (new_file("tests/conftest.py") + new_file("tests/test_link.py", "120000") +
                 new_file("tests/../test_path.py") + b"diff --git a/tests/test_x.py b/tests/test_x.py\n"
                 b"--- a/tests/test_x.py\n+++ b/tests/test_x.py\n@@ -1 +1 @@\n-before\n+after\n")
        patch = src + test + other + nested
        sha = hashlib.sha256(patch).hexdigest()
        self.assertEqual(select_patch(patch, None, False), (patch, []))
        self.assertEqual(select_patch(patch, sha, True),
                         (src + other, ["tests/test_parser.py", "tests/sub/parser_test.py"]))
        for bad, digest in [(patch, None), (patch, "0"*64), (test, hashlib.sha256(test).hexdigest()),
                            (src, hashlib.sha256(src).hexdigest())]:
            with self.assertRaises(ValueError):
                select_patch(bad, digest, True)

    def run_fake(self, output, *, applied, statuses=None, **kwargs):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.client = Mock()
        self.client.containers.create.return_value.id = "c1"
        spec = SimpleNamespace(instance_id="example")

        def run_instance(spec, pred, *, client, run_id, **options):
            client.containers.create()
            log = self.root/run_id/pred["model_name_or_path"]/spec.instance_id
            log.mkdir(parents=True)
            if output is not None:
                (log/'test_output.txt').write_text(output)
            return "example", {"example": {"resolved": False, "patch_successfully_applied": applied,
                                           "tests_status": statuses}}

        grading = SimpleNamespace(run_instance=run_instance, RUN_EVALUATION_LOG_DIR=self.root)
        return grade(grading, spec, {"model_name_or_path": "evo"}, self.client, self.root, **kwargs)

    def test_escape_discrepancy_is_held_and_preserves_official_zero(self):
        status = {"FAIL_TO_PASS": {"success": ["target"], "failure": []},
                  "PASS_TO_PASS": {"failure": ["test_r.py::test_case[é]"]}}
        with self.assertRaisesRegex(RuntimeError, "test_id_escape_mismatch"):
            self.run_fake(r"PASSED test_r.py::test_case[\xe9]", applied=True, statuses=status)
        meta = json.loads((self.root/"grader.json").read_bytes())
        self.assertIs(meta["reported_resolved"], False)
        self.assertIs(meta["verified"], False)
        row = json.loads((self.root/"unverified-report.json").read_bytes())["example"]
        self.assertIs(row["resolved"], False)
        self.assertEqual(row["tests_status"], status)

    def test_rejects_incomplete_report_and_records_all_causes(self):
        with self.assertRaisesRegex(RuntimeError, "test_patch_conflict"):
            self.run_fake(COLLISION, applied=False)
        meta = json.loads((self.root/'grader.json').read_bytes())
        self.assertFalse(meta["verified"])
        self.assertEqual(meta["issues"], ["test_patch_conflict", "pytest_snail_teardown",
                                          "official_patch_not_applied"])
        with self.assertRaisesRegex(RuntimeError, "official_patch_not_applied"):
            self.run_fake("1 passed", applied=False)
        with self.assertRaisesRegex(RuntimeError, "missing_test_output"):
            self.run_fake(None, applied=True)

    def test_grading_preserves_zero_and_isolates_plugin_override(self):
        report = self.run_fake("1 failed", applied=True)
        self.assertFalse(report[1]["example"]["resolved"])
        self.assertNotIn("environment", self.client.containers.create.call_args.kwargs)
        with self.assertRaisesRegex(ValueError, "diagnostic only"):
            self.run_fake("1 passed", applied=True, disable_snail=True)
        self.run_fake("1 failed", applied=True, diagnostic=True, disable_snail=True)
        env = self.client.containers.create.call_args.kwargs["environment"]
        self.assertEqual(env["PYTEST_ADDOPTS"], "-p no:snail -p no:pytest_snail")
