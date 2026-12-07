"""Public entry-point regressions: configuration, collection and adapter contracts."""
from contextlib import redirect_stdout
from dataclasses import asdict
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from sage3 import Graph, Trace, run
from sage3.__main__ import main
from sage3.accounting import snapshot
from sage3.core import merge_config
from sage3.experiment import collect, run_case
from sage3.maintenance import ActionRecovery, RepairPolicy
from test_sage3 import CLICK, Desktop, Model, native_desktop, png


class InterfaceTests(unittest.TestCase):
    def cli(self, arguments):
        """Exercise the actual CLI and runner with zero external model/VM calls."""
        desktop = native_desktop(png("green"))
        desktop.evaluate.return_value = 1
        sdk = SimpleNamespace(DesktopEnv=lambda **kwargs: desktop)
        with patch.dict(sys.modules, {"desktop_env": SimpleNamespace(), "desktop_env.desktop_env": sdk}), \
                patch("sage3.__main__.OpenCUAClient", side_effect=lambda **kwargs: Model()) as client, \
                patch.dict("os.environ", {"SAGE_BASE_URL": "http://unused", "SAGE_API_KEY": "offline"}), \
                patch.object(sys, "argv", ["sage", *arguments]), redirect_stdout(StringIO()):
            main()
        return client.call_args.kwargs["settings"]

    def test_cli_partial_override_retains_manifest_limits_and_repair_budget(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root/"tasks.json"
            manifest.write_text(json.dumps({"tasks": [{"id": "a", "instruction": "green"}],
                "settings": {"max_calls": 7, "max_actions": 2, "max_tokens": 700},
                "repair": {"attempts_per_error": 1, "calls_per_episode": 3}}), encoding="utf-8")
            config = root/"config.json"
            config.write_text(json.dumps({"settings": {"model": "offline-model"},
                                          "repair": {"calls_per_episode": 4}}), encoding="utf-8")
            out = root/"batch"
            settings = self.cli(["--manifest", str(manifest), "--config", str(config), "--path-to-vm", "offline",
                                 "--case-version", "test", "--out", str(out)])
            self.assertEqual((settings.model, settings.max_calls, settings.max_actions, settings.max_tokens),
                             ("offline-model", 7, 2, 700))
            saved = json.loads((out/"manifest.json").read_text())
            self.assertEqual(saved["repair"], {"attempts_per_error": 1, "calls_per_episode": 4})
            self.assertEqual(collect(out)["totals"]["project"]["calls"], 7)

    def test_explicit_null_disables_repair_even_with_cli_flag(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root/"tasks.json"
            manifest.write_text(json.dumps({"tasks": [{"id": "a", "instruction": "green"}],
                                            "repair": asdict(RepairPolicy())}), encoding="utf-8")
            config = root/"config.json"
            config.write_text('{"repair":null}', encoding="utf-8")
            out = root/"batch"
            self.cli(["--manifest", str(manifest), "--config", str(config), "--repair-actions",
                      "--path-to-vm", "offline", "--case-version", "test", "--out", str(out)])
            self.assertIsNone(json.loads((out/"manifest.json").read_text())["repair"])

    def test_graph_override_requires_complete_graph_and_bad_sections_fail(self):
        base = {"settings": {"max_calls": 10}, "graph": Graph().to_dict()}
        merged = merge_config(base, {"settings": {"model": "offline"}, "graph": {"begin": ["converter", "solver"]}})
        with self.assertRaises(ValueError):
            Graph.from_dict(merged["graph"])
        self.assertEqual(base, {"settings": {"max_calls": 10}, "graph": Graph().to_dict()})
        for override in ([], {"settings": None}, {"repair": []}, {"other": {}}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                merge_config(base, override)

    def test_cli_single_case_and_batch_child_have_identical_accounting(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            task = root/"task.json"
            task.write_text('{"id":"a","instruction":"green"}', encoding="utf-8")
            single = root/"single"
            self.cli(["--task", str(task), "--path-to-vm", "offline", "--case-version", "test", "--out", str(single)])
            report = collect(single)
            self.assertEqual((report["completed"], report["full_successes"], report["full_success_rate"]), (1, 1, 1))
            desktop = native_desktop(png("green"))
            desktop.evaluate.return_value = 1
            run_case(json.loads(task.read_text()), lambda task: desktop, lambda task: Model(),
                     trace=Trace(root/"batch/measured/a"))
            batch = collect(root/"batch")
            self.assertEqual(report["totals"], batch["totals"])
            self.assertEqual(report["cases"][0]["task_sha256"], batch["cases"][0]["task_sha256"])
            self.assertEqual(report["totals"]["project"]["calls"], 7)

    def test_collector_ignores_archives_and_rejects_mixed_layout(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            grade = {"task_id": "a", "score": 1, "status": "graded", "elapsed_seconds": 1}
            for directory in (root/"measured/a", root/"archive/old"):
                directory.mkdir(parents=True)
                (directory/"grade.json").write_text(json.dumps(grade), encoding="utf-8")
            self.assertEqual(snapshot(root)["completed"], 1)
            (root/"grade.json").write_text(json.dumps(grade), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "ambiguous run directory"):
                snapshot(root)

    def test_custom_model_receives_deadline_without_client_inheritance(self):
        class Adapter(Model):
            def set_deadline(self, deadline):
                self.deadline = deadline

            def complete(self, role, state, images):
                self.assert_deadline()
                return super().complete(role, state, images)

            def assert_deadline(self):
                if not isinstance(self.deadline, float):
                    raise AssertionError("deadline was not installed before request")
        model = Adapter()
        self.assertEqual(run("green", Desktop(), model).status, "verified")
        # Existing complete()-only adapters remain valid.
        self.assertEqual(run("green", Desktop(), Model()).status, "verified")

    def test_single_action_repair_cannot_drop_the_rest_of_a_sequence(self):
        with TemporaryDirectory() as tmp:
            recovery = ActionRecovery(RepairPolicy(attempts_per_error=1), Path(tmp)/"repairs.jsonl")
            action = recovery.repair('```python\npyautogui.click(100,100)\npyautogui.write("save")',
                                     "unclosed block", "frame", png("white"), 1, lambda state: CLICK)
            self.assertIsNone(action)
            self.assertEqual(recovery.calls, 1)


if __name__ == "__main__":
    unittest.main()
