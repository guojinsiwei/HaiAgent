"""Offline checks with the frozen JS planner, synthetic receipts and a fake transport."""
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import ft_probes as probes
from wire import ROOT, Fault, read, save, serial, sha


def temp(a, i):
    return dict(fixed=.3, high=1., linear=round(max(.3, 1.2-.09*i), 6), delta=.3)[a]


def js(params):
    return json.loads(subprocess.check_output(
        [os.environ.get("DELTA_NODE", "node"), "delta_prefix.mjs"], cwd=ROOT, input=serial(params)))


class Probes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.out = root / "four" / "proposals"
        self.old = root / "delta01" / "confirmed" / "proposals"
        save(root / "plan.json", dict(id="original", tasks=["trial"]))
        states = {}
        for i in [0, 5]:
            history = [dict(role="system", content="test"),dict(role="user", content="Fix bug")]
            steps = [dict(command="ls | head", output="file", returncode=0) for _ in range(i)]
            for s in steps:
                history.extend([dict(role="assistant", content=s["command"]), dict(role="user", content=s["output"])])
            states[i] = dict(task="Fix bug", history=history, steps=steps, scheduled=i == 5)
        self.states, self.calls = states, []
        self.si = serial(states)
        for p in [patch.multiple(probes, ROOT=root, OLD=self.old, snapshot=lambda _:states, _prefix=js),
                  patch.dict(sys.modules, ft_common=types.SimpleNamespace(temperature=temp))]:
            p.start()
            self.addCleanup(p.stop)

    def ask(self, d, arm, task, msgs, t, role):
        self.assertTrue(d.is_dir())
        self.assertEqual(d.parts[-2:], (arm, role))
        self.calls.append((arm,t,role))
        if role == "semantic_planner":
            return "invalid plan"   # Keep fallback samples.
        if arm == "delta":
            self.assertIn("Delta structured task context", msgs[-1]["content"])
        else:
            self.assertEqual(msgs, self.states[int(d.parents[2].name)]["history"])
        return "no command" if arm == "high" else "```bash\nls\n```"

    def test_opening_and_sixth(self):
        for i in [0,5]:
            done = probes.run_draw(self.out, "trial", i, 0, self.ask)
            self.assertEqual(done, probes.run_draw(self.out,"trial",i,0,None))
            self.assertEqual(done["accepted"], None if not i else False)
        self.assertEqual(self.calls.count(("delta",.3,"semantic_planner")),1)
        self.assertEqual(len(self.calls),9)
        self.assertEqual(serial(self.states),self.si)
        self.assertEqual(probes.export_blind(self.out),8)
        rows = [json.loads(s) for s in (self.out/"blind.jsonl").read_bytes().splitlines()]
        self.assertTrue(all(set(r)=={"id","index","task","command"} for r in rows))
        self.assertEqual(sum(r["command"]=="" for r in rows),2)

    def test_reuse_and_drift(self):
        probes.run_draw(self.out,"trial",5,0,self.ask)
        base = self.out/"trial/5/0"
        cfg = dict(model="m")
        state = dict(task="trial",index=5,digest=sha(serial(self.states[5])))
        plan = dict(base_plan="original",spec=dict(states=[state],effective_config=cfg))
        plan["id"] = sha(serial(plan))
        save(self.old/"design.json",plan)
        save(self.old.parent/"selected.json",dict(config=cfg))
        old = self.old/"trial/5/0"
        for name in ["done.json","fixed/choice.json","delta/choice.json"]:
            save(old/name,dict(read(base/name),plan=plan["id"]))
        for a in ["fixed","delta"]:
            save(old/a/"probe.json",read(base/a/"probe/ft_response.json"))
        save(old/"delta_shared/semantic_planner.json",read(base/"delta/semantic_planner/ft_response.json"))
        self.calls.clear()
        done = probes.run_draw(self.out.parent/"two","trial",5,0,self.ask,reuse=True)
        self.assertEqual(done["reused"],["fixed","delta"])
        self.assertCountEqual(self.calls,[("high",1.,"probe"),("linear",.75,"probe")])
        self.states[5]["history"][0]["content"]="modified"
        with self.assertRaises(Fault):
            probes.run_draw(self.out.parent/"third","trial",5,0,None,reuse=True)

if __name__ == "__main__":
    unittest.main()
