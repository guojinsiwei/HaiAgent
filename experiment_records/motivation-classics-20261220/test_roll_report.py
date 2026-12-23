"""Offline synthetic attempts for the rollout report and blinded export."""
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from roll_report import ARMS, read, summarize, write_json


def journal(file, rows):
    file.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


class Report(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "roll"
        self.root.mkdir()
        points = [dict(id="p1", task="hidden-one"), dict(id="p2", task="hidden-one"),
                  dict(id="p3", task="hidden-two")]
        write_json(self.root / "design.json", dict(points=points, repeats=5, arms=ARMS))
        for p in points:
            d = self.root / "points" / p["id"]
            d.mkdir(parents=True)
            step = dict(command="grep z src", result=dict(returncode=1, output="已观察"))
            write_json(d / "prefix.json", dict(goal="Fix the bug.", prefix=[step],
                                               history=[dict(content="hidden history")]))

    def attempt(self, pid, rep, arm, score, turns=1, attempt=1):
        d = self.root / "runs" / pid / str(rep) / arm / f"attempt-{attempt:02}"
        d.mkdir(parents=True)
        write_json(d / "official.json", dict(score=score))
        write_json(d / "solved.json", dict(turns=turns, status="Submitted"))
        model = dict(uid=f"{pid}/{rep}/{arm}/{attempt}", role="solver", requested="alias",
                     provider="relay", endpoint="test", reserve=1, attempt=1)
        journal(d / "physical.jsonl", [dict(model, event="start"), dict(model, event="ok", http=200,
                posted=True, tokens=60, charge=.15, returned="alias", fingerprint="backend")])
        events = []
        for i in range(turns):
            events.append(dict(type="model", role="solver", index=i, response="hidden reply"))
            if i == 1 and arm == "delta":
                events.append(dict(type="refusal", index=i, reason="hidden reason", command="not executed"))
            elif i != 2 or arm != "high":
                cmd = "cat x" if arm == "rb" and i in (3,10) else "cat  x"
                events.append(dict(type="tool", index=i, command=cmd, output="full\nreceipt", returncode=0))
        if arm == "delta":
            events.append(dict(type="controller", index=0,
                               events=[dict(event="roll_initial_plan", natural=False, accepted=True)]))
        journal(d / "events.jsonl", events)
        return d

    def test_paired_hierarchy_and_unmatched_scores(self):
        for arm in ARMS:
            self.attempt("p1", 0, arm, 1)
            self.attempt("p1", 1, arm, 0)
            self.attempt("p2", 0, arm, 1)
            self.attempt("p3", 0, arm, 0)
        self.attempt("p1", 2, "high", 1)
        self.attempt("p1", 2, "rb", 1)
        self.attempt("p1", 3, "delta", 1)
        s = summarize(self.root)
        self.assertFalse((self.root / "analysis").exists())
        self.assertEqual(s["paired"]["triples"], 4)
        self.assertEqual(s["per_point"][0]["paired_repeats"], [0, 1])
        self.assertEqual(s["per_point"][0]["arms"]["high"]["scores"], [1, 0, 1, None, None])
        for arm, v in s["paired"]["arms"].items():
            self.assertEqual((v["scored"], v["passed"], v["points"], v["tasks"]), (4, 2, 3, 2))
            self.assertEqual((v["task_mean"], v["point_mean"]), (.375, .5))
            self.assertEqual(v["usage"]["known_tokens"], 240)
            self.assertEqual(s["arms"][arm]["official"]["usage"]["known_tokens"], 300)
            self.assertEqual(s["arms"][arm]["unpaired_official"]["usage"]["known_tokens"], 60)

    def test_retry_costs_error_and_model_metadata(self):
        d = self.attempt("p1", 0, "high", 0, attempt=2)
        first = d.parent / "attempt-01"
        first.mkdir()
        write_json(first / "failed.json", dict(error="HTTP 429 Bearer confidential"))
        log = first / "physical.jsonl"
        journal(log, [dict(event="start", uid="a", reserve=1),
                      dict(event="error", uid="a", charge=1, posted=True, http=429, unknown=True),
                      dict(event="error", uid="b", charge=0, posted=False, attempt=2, error="TLS"),
                      dict(event="error", uid="c", charge=.01, posted=True, tokens=15,
                           http=200, error="not completed", returned="alias", version="v3"),
                      dict(event="start", uid="d", reserve=.23)])
        with log.open("ab") as f:
            f.write(b'{"uid":')
        h = summarize(self.root)["arms"]["high"]
        self.assertEqual(h["slots"], {"scored":1, "waiting":14})
        self.assertEqual(h["official"]["usage"]["known_cny"], .15)
        self.assertEqual(h["ungraded"]["calls"], 4)
        self.assertEqual(h["ungraded"]["known_tokens"], 15)
        self.assertEqual(h["ungraded"]["unknown_reserved_cny"], 1)
        self.assertEqual(h["ungraded"]["pending_reserved_cny"], .23)
        self.assertEqual(h["ungraded"]["known_cny"], .01)
        self.assertEqual(h["ungraded"]["missing_usage"], 1)
        self.assertEqual(h["http"]["429"], 1)
        self.assertNotIn("confidential", str(h))
        self.assertTrue(any(r["version"] == "v3" for r in h["versions"]))
        self.assertTrue(any(r.get("version_note") == "具体版本未披露" and
                            r["fingerprint"] == "backend" for r in h["versions"]))

    def test_aligned_turns_and_private_mapping(self):
        for a in ARMS:
            self.attempt("p1", 0, a, 1, 12)
            self.attempt("p1", 1, a, 1, 1 if a == "rb" else 5)
        self.attempt("p1", 2, "rb", 0)
        result = summarize(self.root, True)
        c = result["paired"]["command_text"]
        self.assertEqual((c["aligned_turns"], c["all_executed"], c["any_difference"]), (11,9,1))
        self.assertEqual((c["high-rb"], c["rb-delta"], c["high-delta"]), (1,1,0))
        self.assertAlmostEqual(result["paired"]["command_text_point_mean"]["rates"]["high-rb"], 1/9, places=6)
        self.assertEqual((c["delta_refusal"], c["high_missing"]), (1,1))
        self.assertEqual(result["arms"]["delta"]["planner"]["accepted"], 2)
        batch = Path(result["blind"]["batch"])
        mapping = read(batch / "private" / "mapping.json")
        self.assertEqual({row["repeat"] for row in mapping.values()}, {0,1})
        for case, m in mapping.items():
            doc = read(batch / "blind" / (case + ".json"))
            self.assertEqual(set(doc["groups"]), set("ABC"))
            self.assertEqual({g["arm"] for g in m["groups"].values()}, set(ARMS))
            self.assertEqual(len(doc["groups"]["A"]), 10 if m["repeat"] == 0 else 1)
        for file in (batch / "blind").glob("*.json"):
            text = file.read_text(encoding="utf-8")
            for forbidden in ("hidden", "not executed", '"arm"', '"score"', '"role"', '"repeat"'):
                self.assertNotIn(forbidden, text)
        with (batch / "blind" / "labels.csv").open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual((len(rows), sum(int(r["has_receipt"]) for r in rows)), (33,31))
        self.assertNotEqual(summarize(self.root, True)["blind"]["batch"], str(batch))

    def test_no_scores_and_conflicting_grades(self):
        self.assertEqual(summarize(self.root)["paired"]["triples"], 0)
        self.attempt("p1", 0, "high", 0)
        self.attempt("p1", 0, "high", 1, attempt=2)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            summarize(self.root)

    def test_cli_json_is_utf8_when_piped(self):
        for arm in ARMS:
            self.attempt("p1", 0, arm, 1)
        script = Path(__file__).with_name("roll_report.py")
        raw = subprocess.check_output([sys.executable, "-B", str(script), "--root", str(self.root), "--blind"])
        report = json.loads(raw.decode("utf-8"))
        self.assertEqual(report["blind"]["cases"], 1)
        self.assertEqual(report["arms"]["high"]["versions"][0]["version_note"], "具体版本未披露")


if __name__ == "__main__":
    unittest.main()
