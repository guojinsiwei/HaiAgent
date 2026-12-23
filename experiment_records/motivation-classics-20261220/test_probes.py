"""Offline tests. Fake client writes the same journal and exchange schema as wire.Client."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import probes as p
from solver import POLICY
from wire import MSG, log


class Fake:
    requests = []
    def __init__(self, folder, arm, task, cfg, deadline, cap):
        self.folder, self.arm, self.task, self.cfg, self.cap = folder, arm, task, cfg, cap

    def ask(self, ctx, temp, index, role, limit, retries):
        assert role == "probe" and retries == 0 and self.cap > 0
        self.requests.append((self.arm, index, ctx))
        return record(self.folder, self.cfg, self.arm, index, ctx, role)


def record(folder, cfg, arm, index, ctx, role):
    body = p._body(ctx, cfg, p.temperature(arm, index), 4096)
    uid = folder.name + arm + str(index)
    text = "response-" + uid
    row = dict(uid=uid, arm=arm, task="q", step=index, temperature=p.temperature(arm, index),
               role=role, reserve=0.2, body_sha=p.sha(p.serial(body)))
    log(folder/"calls.jsonl", dict(row, event="start"))
    log(folder/"calls.jsonl", dict(row, event="ok", charge=0.01, response_sha=p.sha(text.encode())))
    p.save(folder/"exchanges"/(uid+".json"), dict(uid=uid, text=text, body=body))
    return text


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(p, "ROOT", self.root))
        self.base = self.root/"probes/q"
        self.plan = dict(tasks=["q"], policy=dict(POLICY), probes="4", id="plan",
                         config=dict(model="mock", path=p.CHAT, extra=dict(reasoning_effort="none")))
        Fake.requests.clear()

    def populate(self, sixth=True, where=0):
        self.tail = [dict(role=r, content=f"fixed step {i}") for i in range(5) for r in ("assistant","user")]
        for arm in p.ARMS:
            folder = self.root/"runs"/arm/"q/attempt-01"
            ctx = [dict(role="system",content="rule"),dict(role="user",content="issue")]
            if arm == "rb":
                ctx[where]["content"] += " memory"
            record(folder,self.plan["config"],arm,0,ctx,"solver")
            if sixth:
                record(folder,self.plan["config"],arm,5,ctx+(self.tail if arm=="fixed" else []),"solver")
            p.save(folder/"solved.json",dict(task="q",plan="plan",arm=arm,cost_estimate=0.02,turns=6 if sixth else 1))

    def run_probe(self):
        return p.probe("q",self.plan,Fake)

    def test_pending(self):
        self.assertIsNone(self.run_probe())
        self.assertFalse(Fake.requests)

    def test_samples(self):
        self.populate(where=1)
        r = self.run_probe()
        self.assertEqual(len(Fake.requests),20)
        self.assertEqual([sum(s["reused"] for s in c["samples"]) for c in r["cells"]], [1,1,1,1,0,0])
        self.assertTrue(all(len(c["samples"]) == 4 for c in r["cells"]))
        self.assertAlmostEqual(r["probe_spent"],.2)
        for arm, index, ctx in Fake.requests:
            self.assertEqual(ctx[2:], self.tail if index == 5 else [])
            self.assertEqual("memory" in ctx[1]["content"],arm=="rb")
        self.assertEqual(r,self.run_probe())
        self.assertEqual(len(Fake.requests),20)
        blind = p.read(self.base/"blind.json")
        self.assertEqual(len(blind),24)
        self.assertEqual({s["id"]:s["response"] for s in blind},
                         {s["blind_id"]:s["response"] for c in r["cells"] for s in c["samples"]})

    def test_missing_and_resume(self):
        self.plan["config"]["path"] = MSG
        self.populate(sixth=False)
        r = self.run_probe()
        self.assertEqual(len(Fake.requests),9)
        self.assertEqual(r["missing"][0]["index"],5)
        self.assertTrue(all(("memory" in ctx[0]["content"]) == (a=="rb") for a,i,ctx in Fake.requests))
        (self.base/"done.json").unlink()
        self.run_probe()
        self.assertEqual(len(Fake.requests),9)

    def test_budget(self):
        self.populate()
        log(self.root/"runs/fixed/q/attempt-00/calls.jsonl",dict(event="start",uid="pending",reserve=49.9))
        with self.assertRaises(p.Budget):
            self.run_probe()
        self.assertFalse(Fake.requests)

    def test_unknown_no_replay(self):
        self.populate()
        class Broken(Fake):
            def ask(self,*args,**kwargs):
                log(self.folder/"calls.jsonl",dict(event="start",uid="pending",reserve=0.5))
                raise TimeoutError()
        with self.assertRaises(TimeoutError):
            p.probe("q",self.plan,Broken)
        with self.assertRaises(p.Fault):
            self.run_probe()
        self.assertFalse(Fake.requests)


if __name__=="__main__":
    unittest.main()
