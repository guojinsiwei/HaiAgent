"""Exercise effect/cleanup boundaries without starting a VM or calling a model."""
import importlib.util
import json
from pathlib import Path
import tempfile
import types
import unittest
from contextlib import nullcontext
from fractions import Fraction
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location("hld_test_native", Path(__file__).resolve().parents[1] /
                                             "experiments/osworld_environment.py")
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)
PNG = b"\x89PNG\r\n\x1a\nframe"


class EnvironmentTests(unittest.TestCase):
    def desktop(self, directory):
        obj = native.NativeDesktop.__new__(native.NativeDesktop)
        obj.out = Path(directory)
        obj.cleaned = False
        obj.owner = "owner"
        obj.key = "trial"
        obj.pool = Mock()
        obj.stop = lambda: False
        obj._cwd = Path.cwd()
        return obj

    def test_structured_action_uses_native_step_and_checks_receipt(self):
        class Env:
            def step(self, action, pause):
                self.controller.execute_python_command("compiled by official controller")
                return {"screenshot": PNG}, 0, False, {}
        with tempfile.TemporaryDirectory() as directory:
            obj = self.desktop(directory)
            obj.env = Env()
            obj.env.controller = types.SimpleNamespace(execute_python_command=Mock(return_value={"returncode": 0}))
            obj.env.step = Mock(side_effect=AssertionError("Old string-only QEMU wrapper must not run"))
            result = obj.step({"action_type": "CLICK", "parameters": {"x": 10, "y": 20}})
            self.assertEqual(result["screenshot"], PNG)
            obj.env.controller.execute_python_command.assert_called_once()
            obj.env.step.assert_not_called()

    def test_official_real_scalar_is_preserved_and_invalid_values_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            obj = self.desktop(directory)
            obj.env = Mock()
            with patch.object(native, "_deadline", return_value=nullcontext()):
                for score in (0, 1., Fraction(3, 4)):
                    obj.env.evaluate.return_value = score
                    self.assertEqual(obj.score(), float(score))
                for score in (None, True, False, "1", [1], float("nan"), float("inf"), -0.1, 1.1):
                    obj.env.evaluate.return_value = score
                    with self.subTest(score=score), self.assertRaises(RuntimeError):
                        obj.score()

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "Production numpy scalar check")
    def test_official_numpy_audio_score(self):
        import numpy as np
        with tempfile.TemporaryDirectory() as directory:
            obj = self.desktop(directory)
            obj.env = Mock(evaluate=Mock(return_value=np.exp(-0.25)))
            with patch.object(native, "_deadline", return_value=nullcontext()):
                self.assertEqual(obj.score(), float(np.exp(-0.25)))
            self.assertEqual(json.loads((obj.out / "official-score.json").read_text())["native_type"],
                             "numpy.float64")

    def test_unknown_command_result_is_never_replayed(self):
        class Env:
            def step(self, action, pause):
                self.controller.execute_python_command("action")
                raise AssertionError("No continuation after unknown effect")
        with tempfile.TemporaryDirectory() as directory:
            obj = self.desktop(directory)
            obj.env = Env()
            execute = Mock(return_value=None)
            obj.env.controller = types.SimpleNamespace(execute_python_command=execute)
            with self.assertRaisesRegex(RuntimeError, "unknown"):
                obj.step({"action_type": "CLICK"})
            execute.assert_called_once()
            self.assertIs(obj.env.controller.execute_python_command, execute)

    def test_python_string_is_rejected_before_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            obj = self.desktop(directory)
            obj.env = Mock()
            with self.assertRaises(ValueError):
                obj.step("pyautogui.click(1,2)")
            self.assertEqual(obj.env.mock_calls, [])

    def test_failed_cleanup_keeps_lease_and_records_hold(self):
        with tempfile.TemporaryDirectory() as directory:
            obj = self.desktop(directory)
            obj.env = Mock()
            obj._reconcile_container = Mock(side_effect=RuntimeError("still exists"))
            with self.assertRaises(RuntimeError):
                obj.close()
            obj.pool.release.assert_not_called()
            self.assertFalse(json.loads((obj.out / "cleanup.json").read_text())["cleaned"])
            self.assertTrue((obj.out / "ENVIRONMENT-HOLD.json").exists())

    def test_verified_cleanup_releases_once(self):
        with tempfile.TemporaryDirectory() as directory:
            obj = self.desktop(directory)
            obj.env = Mock()
            obj._reconcile_container = Mock()
            obj.close()
            obj.close()
            obj.pool.release.assert_called_once_with("osworld_verified", "trial")
            obj.env.close.assert_called_once()

    def test_foreign_intent_cannot_be_cleaned(self):
        with tempfile.TemporaryDirectory() as directory:
            obj = self.desktop(directory)
            (obj.out / "container-intent.json").write_text(json.dumps({"name": "other", "pid": -1}))
            with self.assertRaisesRegex(RuntimeError, "another worker"):
                obj._reconcile_container()


if __name__ == "__main__":
    unittest.main()
