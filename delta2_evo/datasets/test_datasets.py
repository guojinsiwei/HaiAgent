"""Offline checks on the two real ID indexes and isolated host boundaries."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import build, host
else:
    import build
    import host


class DatasetTests(unittest.TestCase):
    def test_real_index_and_pilot(self):
        pilot = build.read_manifest(build.ROOT / "pilot.json")
        self.assertEqual(build.build(), pilot)
        full = build.build(train=None, validation=None)["tasks"]
        self.assertEqual(len(full), 2528)
        self.assertEqual(len({r["id"] for r in full}), len(full))
        self.assertTrue(all(r["sourceSplit"] == "train" for r in full))
        self.assertEqual({r["group"] for r in full if r["split"] == "train"} &
                         {r["group"] for r in full if r["split"] == "validation"}, set())
        for domain, size in [("appworld", 90), ("swegym", 2438)]:
            self.assertEqual(sum(r["benchmark"] == domain for r in full), size)
            for split, count in [("train", 12), ("validation", 6)]:
                rows = [r for r in pilot["tasks"] if r["benchmark"] == domain and r["split"] == split]
                self.assertEqual(rows, [r for r in full if r["benchmark"] == domain and r["split"] == split][:count])
        with self.assertRaises(ValueError):
            build.build(train=100)

    def test_reject_leakage(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "manifest.json"
            for key, value in [("group", "incorrect"), ("split", "validation"),
                               ("sourceSplit", "test"), ("id", "appworld:not-a-train-task")]:
                bad = build.build()
                bad["tasks"][0][key] = value
                f.write_text(json.dumps(bad))
                with self.assertRaises(ValueError):
                    build.read_manifest(f)

    def test_appworld_trusted_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, files = Path(tmp) / "data", Path(tmp) / "public"
            task = build.build()["tasks"][0]["task"]
            path = data / "tasks" / task
            for sub in [data / "datasets", data / "api_docs", data / "base_dbs",
                        path / "dbs", path / "ground_truth"]:
                sub.mkdir(parents=True)
            (data / "datasets/train.txt").write_text(task)
            (data / "version.txt").write_text("0.1.0")
            (path / "ground_truth/answer").write_text("secret")
            (path / "specs.json").write_text(json.dumps(dict(instruction="Task example",
                                                            supervisor={"first_name": "Tester"},
                                                            datetime="2020-01-01")))
            prompt = host.public_world(data, task, files)
            self.assertIn("Task example", prompt)
            self.assertNotIn("secret", prompt)
            self.assertFalse(list(files.rglob("ground_truth")))
            with self.assertRaises(ValueError):
                host.public_world(data, "test_1", Path(tmp) / "next")

    @patch.object(host.os, "getgid", create=True, new=lambda: 1000)
    @patch.object(host.os, "getuid", create=True, new=lambda: 1000)
    def test_solve_contract_and_grades(self):
        job = dict(task="appworld:example", experiment="hash", benchmark="appworld")
        seen = {}
        host.invoke(lambda spec: seen.update(spec) is None, job, "image", [], "/app")
        self.assertEqual(seen["environment"]["KZ_APPWORLD"], "1")
        self.assertEqual(seen["environment"]["DELTA2_TASK_ID"], job["task"])
        self.assertEqual(seen["taskInstructionPath"], "EVO_TASK.md")
        with self.assertRaises(RuntimeError):
            host.invoke(lambda _: False, job, "image", [], "/app")
        for ok in (False, True):
            self.assertEqual(host.app_score(dict(success=ok, pass_count=int(ok), total_count=1)), int(ok))
            self.assertEqual(host.gym_score("Ab", {"ab": dict(resolved=ok, patch_successfully_applied=True)}), int(ok))
        with self.assertRaises(ValueError):
            host.app_score(dict(success=False, pass_count=0, total_count=0))
        with self.assertRaises(ValueError):
            host.gym_score("Ab", {"ab": dict(resolved=False, patch_successfully_applied=False)})

    def test_no_fabricated_zero_on_error(self):
        row = build.build()["tasks"][0]
        job = {**row, "task": row["id"]}
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            official = out / "official.json"
            with patch.object(host, "appworld", side_effect=RuntimeError("grader failed")):
                with self.assertRaises(RuntimeError):
                    host.evaluate(job, out, out / "first", None, app_data=tmp)
            self.assertFalse(official.exists())
            with patch.object(host, "appworld", return_value=("a" * 64, 0)):
                self.assertEqual(host.evaluate(job, out, out / "second", None, app_data=tmp), "a" * 64)
                self.assertEqual(json.loads(official.read_bytes()), dict(id=row["id"], score=0))
                with self.assertRaises(ValueError):
                    host.evaluate(job, out, out / "third", None, app_data=tmp)


if __name__ == "__main__":
    unittest.main()
