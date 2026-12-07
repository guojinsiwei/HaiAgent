import json
import unittest
from contextlib import redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest.mock import MagicMock, Mock, patch

from PIL import Image
from sage.agent import Limits, Trace
from sage.benchmark import run_osworld
from sage.cli import main
from sage.learning import Policy
from sage.types import Action, Reply, Usage


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.trace = Trace(Path(directory.name) / "episode")
        self.task = {"id": "fixture", "instruction": "Confirm the green screen"}
        self.model = Mock(model="fixed", max_image_pixels=3136)
        self.model.predict.return_value = Reply("done", Usage(4, 1))
        self.model.action.return_value = Action("done", {"answer": "green"})
        self.model.review.return_value = Reply('{"accept":true,"evidence":"Green background"}', Usage(4, 1))
        image = BytesIO()
        Image.new("RGB", (56, 56), "green").save(image, format="PNG")
        obs = {"screenshot": image.getvalue()}
        self.desktop = Mock(action_space="computer_13", provider_name="fixture", snapshot_name="clean")
        self.desktop.reset.return_value = obs
        self.desktop.controller.get_screenshot.return_value = obs["screenshot"]
        self.desktop.step.return_value = obs, 0, True, {"done": True}
        self.desktop.evaluate.return_value = 0.25

    def execute(self, **kwargs):
        return run_osworld(self.desktop, self.task, self.model, trace=self.trace, case_version="revision",
                           split="validation", **kwargs)

    def test_official_partial_grade_joins_exact_trace(self):
        grade = self.execute(seed=42)
        self.desktop.reset.assert_called_once_with(task_config=self.task, seed=42)
        self.desktop.step.assert_called_once_with("DONE")
        self.desktop.evaluate.assert_called_once()
        self.desktop.close.assert_not_called()
        self.assertEqual((grade["score"], grade["status"]), (0.25, "graded"))
        out = StringIO()
        with redirect_stdout(out):
            code = main(["trial", "--run", str(self.trace.directory),
                         "--grade", str(self.trace.directory / "grade.json")])
        trial = json.loads(out.getvalue())
        self.assertEqual((code, trial["score"], trial["tokens"], trial["split"]), (0, 0.25, 10, "validation"))

    def test_repeated_block_does_not_submit_a_claim_of_infeasibility(self):
        self.model.action.return_value = Action("fail", {"reason": "infeasible"})
        self.desktop.evaluate.return_value = 0
        grade = self.execute()
        self.desktop.step.assert_not_called()
        self.assertEqual((grade["episode_status"], grade["terminal_action"], grade["score"]),
                         ("unverified", None, 0))

    def test_call_limit_grades_current_state(self):
        grade = self.execute(limits=Limits(max_calls=1))
        self.desktop.step.assert_not_called()
        self.assertEqual((grade["episode_status"], grade["score"]), ("call_limit", 0.25))

    def test_official_evaluator_exception_is_null(self):
        self.desktop.evaluate.side_effect = RuntimeError("evaluator unavailable")
        grade = self.execute()
        self.assertEqual((grade["status"], grade["score"]), ("evaluation_error", None))

    def test_reset_error_saves_null_and_never_calls_model(self):
        self.desktop.reset.side_effect = RuntimeError("VM unavailable")
        grade = self.execute()
        self.model.predict.assert_not_called()
        self.desktop.evaluate.assert_not_called()
        result = json.loads((self.trace.directory / "result.json").read_text())
        self.assertEqual((grade["score"], result["run_id"]), (None, grade["run_id"]))

    def test_cli_constructs_and_closes_its_own_desktop(self):
        base = self.trace.directory.parent
        task_path = base / "task.json"
        task_path.write_text(json.dumps(self.task))
        official_module = ModuleType("desktop_env.desktop_env")
        official_module.DesktopEnv = Mock(return_value=self.desktop)
        client = MagicMock(wraps=self.model)
        client.model, client.max_image_pixels = "fixture", 3136
        modules = {"desktop_env": ModuleType("desktop_env"), "desktop_env.desktop_env": official_module}
        with patch.dict("sys.modules", modules), patch("sage.cli._settings", return_value=(Policy(), Limits(), client)):
            with redirect_stdout(StringIO()):
                code = main(["osworld", "--task", str(task_path), "--out", str(base / "cli-run"),
                             "--provider", "vmware", "--path-to-vm", "test.vmx", "--seed", "3"])
        self.assertEqual(code, 0)
        official_module.DesktopEnv.assert_called_once_with(provider_name="vmware", path_to_vm="test.vmx",
            action_space="computer_13", headless=True, require_a11y_tree=False, require_terminal=False)
        self.desktop.close.assert_called_once_with()
