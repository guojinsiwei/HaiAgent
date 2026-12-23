import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch
import unittest

if __package__:
    from . import grade_fix as fix
else:
    import grade_fix as fix


class HydraRepairTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.nodes = [f"tests/hydra.py::test_{i}" for i in range(263)]
        self.image = Mock()
        self.image.images.get.return_value.id = fix.IMAGE
        self.image.containers.create.return_value.id = "actual"
        self.spec = SimpleNamespace(instance_id=fix.TASK, FAIL_TO_PASS=self.nodes[:4],
                                    PASS_TO_PASS=self.nodes[4:259])
        self.script = b"pytest -rA --tb=long tests/hydra.py"
        self.source = SimpleNamespace(RUN_EVALUATION_LOG_DIR=self.root, run_instance=self.run_instance)
        self.outputs = [f"PASSED {name}" for name in self.nodes]
        self.outputs[0] = f"FAILED {self.nodes[0]} - regular test failure"
        self.original = fix.harness.grade
        self.addCleanup(setattr, fix.harness, "grade", self.original)
        fix.install()
        fix.install()

    def run_instance(self, spec, pred, client, run_id, **kwargs):
        client.containers.create(image="fixture", environment={"PYTEST_ADDOPTS": "-rA", "PRESERVE": "ok"})
        folder = self.root / run_id / pred["model_name_or_path"] / spec.instance_id
        folder.mkdir(parents=True)
        (folder / "eval.sh").write_bytes(self.script)
        (folder / "test_output.txt").write_text("collected 263 items\n" + "\n".join(self.outputs))
        return spec.instance_id, {spec.instance_id: dict(patch_successfully_applied=True, resolved=False)}

    def invoke(self, **options):
        with patch.object(fix, "SCRIPT", hashlib.sha256(b"pytest -rA --tb=long tests/hydra.py").hexdigest()):
            return fix.harness.grade(self.source, self.spec, {"model_name_or_path": "test"},
                                     self.image, self.root, **options)

    def meta(self):
        return json.loads((self.root / "grader.json").read_bytes())

    def test_valid_zero_is_preserved(self):
        self.assertFalse(self.invoke()[1][fix.TASK]["resolved"])
        env = self.image.containers.create.call_args.kwargs["environment"]
        self.assertEqual(env, {"PYTEST_ADDOPTS": "-rA " + fix.OPTS, "PRESERVE": "ok"})
        meta = self.meta()
        self.assertEqual(meta["repair"]["executed"], 263)
        self.assertTrue(meta["verified"])
        self.assertFalse(meta["diagnostic"])

    def test_unchanged_other_task(self):
        self.spec.instance_id = "other"
        self.invoke()
        self.assertNotIn("repair", self.meta())
        self.assertEqual(self.image.containers.create.call_args.kwargs["environment"]["PYTEST_ADDOPTS"], "-rA")

    def test_diagnostic_stays_diagnostic(self):
        with self.assertRaisesRegex(ValueError, "diagnostic only"):
            self.invoke(disable_snail=True)
        self.invoke(diagnostic=True, disable_snail=True)
        self.assertTrue(self.meta()["diagnostic"])
        self.assertNotIn("repair", self.meta())

    def test_wrong_image(self):
        self.image.images.get.return_value.id = "other"
        with self.assertRaisesRegex(RuntimeError, "image"):
            self.invoke()
        self.image.containers.create.assert_not_called()

    def test_missing_required_node_even_if_count_unchanged(self):
        self.outputs[3] = "PASSED tests/hydra.py::unrelated"
        with self.assertRaisesRegex(RuntimeError, "incomplete"):
            self.invoke()
        self.assertFalse(self.meta()["verified"])

    def test_partial_run(self):
        self.outputs.pop()
        with self.assertRaisesRegex(RuntimeError, "incomplete"):
            self.invoke()
        self.assertFalse(self.meta()["verified"])

    def test_script_drift(self):
        self.script += b" --ignore=tests"
        with self.assertRaisesRegex(RuntimeError, "script changed"):
            self.invoke()
        self.assertFalse(self.meta()["verified"])

    def test_bad_teardown_quarantined(self):
        self.outputs += ["pytest_snail/plugin.py in pytest_unconfigure",
                         "AssertionError: plugin is not registered"]
        with self.assertRaisesRegex(RuntimeError, "pytest_snail_teardown"):
            self.invoke()
        self.assertFalse(self.meta()["verified"])


if __name__ == "__main__":
    unittest.main()
