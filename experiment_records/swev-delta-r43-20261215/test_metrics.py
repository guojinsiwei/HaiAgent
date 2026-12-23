"""Synthetic journal tests. No model, Docker, network or evaluation required."""
import json
import tempfile
import unittest
from pathlib import Path

from metrics import measure, summarize


class TestMetrics(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        (self.path / "kz").mkdir()

    def write(self, file, *rows):
        (self.path / file).write_text("".join(json.dumps(r) + "\n" for r in rows))

    def bill(self, mismatch=False):
        calls, ledgers = [], []
        for i in range(2):
            key = dict(lease=str(i), task="sweverified:test", arm="delta", experiment="exp")
            usage = dict(input_tokens=100, output_tokens=8, cache_read_input_tokens=20,
                         cache_creation_input_tokens=3)
            calls.extend([
                dict(key, event="request", role="critic", endpoint="https://example.invalid",
                     requested_model="model-a", retryOf="0" if i else None),
                dict(key, event="llm_identity", returned_model="model-a"),
                dict(key, event="response", response_id=str(i)),
                dict(key, event="settlement_accepted", usage=usage, tokens=sum(usage.values())),
            ])
            ledgers.extend([dict(event="terminal", lease=str(i), response_id=str(i), usage=usage),
                            dict(event="settled", lease=str(i), usage=usage if not mismatch or i else {})])
        self.write("provider-events.jsonl", *calls)
        self.write("host-ledger.jsonl", *ledgers)

    def test_partial_then_complete(self):
        self.write("pair-identity.json", dict(task="sweverified:test", arm="delta", experiment="exp"))
        incomplete = measure(self.path)
        self.assertEqual(incomplete["task"], "test")
        self.assertIsNone(incomplete["score"])
        self.assertIsNone(incomplete["tokens"])
        self.assertFalse(incomplete["reconciled"])
        self.bill()
        self.write("official.json", dict(id="test", score=0))
        row = measure(self.path)
        self.assertEqual(row["score"], 0)
        self.assertEqual(row["tokens"], 262)
        self.assertEqual(row["usage"]["cache_read_input_tokens"], 40)
        self.assertEqual(row["roles"]["critic"]["tokens"], 262)
        self.assertEqual(row["retries"], 1)
        self.assertTrue(row["reconciled"])
        self.assertEqual(row["versions"][0]["count"], 2)
        self.assertEqual(row["versions"][0]["disclosure"], "具体版本未披露")
        self.write("official.json", dict(id="sweverified:other", score=1))
        self.assertIsNone(measure(self.path)["score"])

    def test_disagreeing_ledgers_do_not_get_estimated(self):
        self.bill(mismatch=True)
        self.write("official.json", dict(id="sweverified:test", score=1))
        row = measure(self.path)
        self.assertEqual(row["settled"], 1)
        self.assertFalse(row["reconciled"])
        self.assertEqual(row["score"], 1)
        self.assertEqual(row["tokens"], 131)
        self.assertIsNone(summarize([row])["arms"]["delta"]["tokens"])

    def test_distinct_critic_checks_per_session_and_final_decision(self):
        receipt = dict(evidence_id="E1", command_execution="succeeded",
                       passed=True, check_available=True)
        rows = [dict(event="critic_check_result", executed=True, evidence="E1",
                     available=True, passed=True),
                dict(event="critic_review", accepted=False, receipts=[receipt]),
                dict(event="critic_receipt_reused"),
                dict(event="critic_review", accepted=True,
                     receipts=[dict(receipt, reused_current_receipt=True),
                               dict(receipt, evidence_id="E2")])]
        self.write("kz/a.jsonl", *rows)
        row = measure(self.path)
        self.assertTrue(row["last_critic_accepted"])
        m = row["mechanisms"]
        self.assertEqual(m["critic_checks_executed"], 2)
        self.assertEqual(m["critic_checks_passed"], 2)
        self.assertEqual(m["critic_verdicts"], 2)
        self.assertEqual(m["critic_reused"], 1)
        self.write("kz/a.jsonl", dict(event="critic_checks_unavailable"))
        self.assertIsNone(measure(self.path)["last_critic_accepted"])

    def test_selection_switch_and_complete_observation_are_distinct(self):
        rows = [
            dict(event="semantic_route_selected", to="D1", proposed_ids=["D1", "D2"]),
            dict(event="semantic_route_selected", to="D1", trigger={"kind": "route_window"}, **{"from": "D1"}),
            dict(event="monitor_review", review={"verdict": "stalled"}),
            dict(event="semantic_route_switched", to="D2", trigger={"kind": "monitor_stalled"}, **{"from": "D1"}),
            dict(event="evo_decision", action="native", decisionId="k1", revision=0),
            dict(event="evo_decision", action="branch", decisionId="k2", revision=1),
            dict(event="evo_selection", decisionId="k2", action="branch", revision=2, adopted=True, selected="D2"),
            dict(event="semantic_route_observation", revision=1, route_id="D2", executed=True, complete=True),
            dict(event="semantic_route_observation", revision=2, route_id="D2", executed=False, complete=True)]
        self.write("kz/a.jsonl", *rows)
        m = measure(self.path)["mechanisms"]
        self.assertEqual(m["route_choices"], 3)
        self.assertEqual(m["route_candidates"], 2)
        self.assertEqual(m["route_switches"], 1)
        self.assertEqual(m["monitor_switches"], 1)
        self.assertEqual(m["evo_interventions"], 1)
        self.assertEqual(m["evo_executed"], 0)
        self.write("kz/a.jsonl", *rows, *[dict(rows[-1], executed=True)] * 2)
        self.assertEqual(measure(self.path)["mechanisms"]["evo_executed"], 1)

    def test_pairing_never_picks_best_attempt(self):
        self.bill()
        base = measure(self.path)
        rows = [dict(base, task=t, arm=a, score=s) for t, a, s in (
            ("1", "delta", 1), ("1", "r43", 1), ("2", "delta", 0),
            ("2", "r43", 1), ("3", "delta", 1), ("3", "r43", None))]
        summary = summarize(rows)
        self.assertEqual(summary["paired_tasks"], ["1", "2"])
        self.assertEqual(summary["joint_tasks"], ["1"])
        self.assertEqual(summary["arms"]["delta"]["tokens"], 786)
        self.assertEqual(summary["paired"]["delta"]["tokens"], 524)
        self.assertEqual(summary["joint"]["delta"]["tokens"], 262)
        self.assertEqual(summary["paired"]["delta"]["success_rate"], 0.5)
        with self.assertRaises(ValueError):
            summarize(rows + [base, base])


if __name__ == "__main__":
    unittest.main()
