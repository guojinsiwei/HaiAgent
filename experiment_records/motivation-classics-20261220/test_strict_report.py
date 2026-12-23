import csv
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import roll_compare
import strict_report as sr


def write(path, **data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) + "\n", encoding="utf-8")


class StrictReport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "strict"
        tests = dict(FAIL_TO_PASS=[0, 1])
        point = dict(id="p", task="t", history_hash="history", image="image", tmp="tmp",
                     origin=dict(task="t", score=0, tests=tests), pre_score=0, pre_tests=tests,
                     source="source", cut=10, reason="failure", evidence=[5, 10])
        self.plan = dict(id="current", points=[point], inherited=[], previous="original",
                         arms=list(sr.ARMS), repeats=10,
                         jobs=[["p", i, a] for i in range(10) for a in sr.ARMS])
        self.save()
        write(self.root / "points/p/prefix.json", prefix=[], goal="goal")
        (self.root.parent / "data").mkdir()
        (self.root.parent / "data/tasks.json").write_text("[]")

    def save(self):
        write(self.root / "design.json", **self.plan)

    def grade(self, i, a, old=False):
        base = (self.root.parent / "old" if old else self.root) / "runs/p" / str(i) / a
        folder = base / "attempt-01"
        ident = dict(plan="original" if old else "current", point="p", repeat=i, arm=a, task="t")
        write(folder / "started.json", **ident, history="history", image="image", tmp="tmp")
        write(folder / "solved.json", **ident, status="Submitted", turns=1)
        write(folder / "official.json", **ident, score=int(a == "high"), status="graded")
        write(folder / "physical.jsonl", uid=f"{i}-{a}", event="ok", charge=0.1, role="solver",
              tokens=100, returned="alias")
        write(folder / "events.jsonl", type="tool", index=0, command="inspect", returncode=0, output="ok")
        return folder

    def test_missing_arms_never_pair_across_repeats(self):
        self.grade(0,"delta")
        self.grade(1,"high")
        self.grade(1,"rb")
        write(self.root / "state.json", active=[1], plan="current", phase="running")
        result = sr.summarize(self.root)
        self.assertEqual(result["progress"]["active"], 1)
        self.assertEqual(result["progress"]["unscored"], 27)
        self.assertEqual(result["paired"]["triples"], 0)
        self.assertIsNone(result["semantic"]["estimates"])
        self.grade(1,"delta")
        result = sr.summarize(self.root)
        self.assertEqual(result["per_point"][0]["paired_repeats"], [1])
        self.assertEqual(result["paired"]["arms"]["high"]["passed"],1)
        self.assertEqual(result["arms"]["delta"]["official"]["usage"]["known_tokens"],200)
        self.assertEqual(result["paired"]["arms"]["delta"]["usage"]["known_tokens"],100)
        self.assertEqual(result["per_point"][0]["breakpoint"]["pre_failed"],1)

    def test_reject_source_or_fork_drift(self):
        p = self.plan["points"][0]
        p["origin"]["score"] = 1
        self.save()
        with self.assertRaisesRegex(ValueError, "failed source"):
            sr.summarize(self.root)
        p["origin"]["score"] = 0
        p["history_hash"] = "changed"
        self.grade(0,"delta")
        self.save()
        with self.assertRaisesRegex(ValueError, "fork mismatch"):
            sr.summarize(self.root)
        self.plan["jobs"].append(self.plan["jobs"][0])
        self.save()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            sr.summarize(self.root)

    def test_reused_link_is_counted_once(self):
        if os.name == "nt":
            # Production runs on Linux. Use simulated link metadata on Windows,
            # where sandboxed users cannot create directory links.
            original = Path.is_symlink
            fake = patch.object(Path, "is_symlink", lambda p: p.parent == self.root / "runs/p/0" or original(p))
            fake.start()
            self.addCleanup(fake.stop)
        for arm in sr.ARMS:
            old = self.grade(0, arm, old=True).parent
            new = self.root / "runs/p/0" / arm
            new.parent.mkdir(parents=True, exist_ok=True)
            if os.name == "nt":
                shutil.copytree(old,new)
            else:
                new.symlink_to(old,target_is_directory=True)
            self.plan["inherited"].append(["p",0,arm])
            self.plan["jobs"].remove(["p",0,arm])
        self.save()
        self.grade(1,"rb")
        result = sr.summarize(self.root)
        self.assertEqual(result["progress"]["scored"],4)
        self.assertEqual(result["progress"]["inherited"],3)
        self.assertEqual(result["progress"]["new_scored"],1)
        self.assertEqual(result["paired"]["triples"],1)
        self.plan["previous"] = "wrong"
        self.save()
        with self.assertRaisesRegex(ValueError,"identity"):
            sr.summarize(self.root)

    def test_blind_labels_do_not_turn_missing_into_agreement(self):
        for _, i, a in self.plan["jobs"]:
            self.grade(i,a)
        result = sr.summarize(self.root, blind=True)
        self.assertEqual(result["progress"]["complete_points"],1)
        self.assertEqual(result["paired"]["command_text"]["any_difference"],0)
        batch = Path(result["blind"]["batch"])
        mapping = sr.report.read(batch / "private/mapping.json")
        self.assertIsNone(sr.summarize(self.root,labels=batch)["semantic"]["estimates"])
        path = batch / "blind/labels.csv"
        with path.open(encoding="utf-8-sig",newline="") as f:
            rows = list(csv.DictReader(f))

        def annotate():
            with path.open("w",encoding="utf-8-sig",newline="") as f:
                out = csv.DictWriter(f,fieldnames=list(rows[0]))
                out.writeheader()
                out.writerows(rows)
            return sr.summarize(self.root,labels=batch)["semantic"]

        for r in rows:
            arm = mapping[r["case"]]["groups"][r["group"]]["arm"]
            r.update(direction=dict(high="A",rb="B",delta="-")[arm],
                     diagnostic_0_1="0", evidence="line")
        rows[0]["evidence"] = ""
        self.assertIsNone(annotate()["estimates"])
        rows[0]["evidence"] = "line"
        s = annotate()
        self.assertEqual(s["labeled_slots"],30)
        self.assertEqual(s["estimates"]["pairs"]["high-rb"]["across"]["estimate"],1)
        self.assertIsNone(s["estimates"]["pairs"]["high-delta"]["matched"]["estimate"])
        self.assertEqual(roll_compare.REPEATS,5)
        rows.append(rows[0])
        with self.assertRaisesRegex(ValueError,"duplicate annotation"):
            annotate()
        rows.pop()
        write(batch / "private/mapping.json", fake="other")
        with self.assertRaisesRegex(ValueError,"modified batch"):
            annotate()


if __name__ == "__main__":
    unittest.main()
