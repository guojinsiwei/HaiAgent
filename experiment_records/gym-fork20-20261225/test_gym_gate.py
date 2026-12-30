"""Offline end-to-end gate tests. Fake only the socket, key and host import."""
import io
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import fork_gate as g
import limit200
from decision_feedback import install


def stream(delta, finish="stop", *, done=True, usage=True, tokens=4, **identity):
    frame = dict(id="chat", model=g.CFG["model"], system_fingerprint=g.FINGERPRINT,
                 choices=[dict(index=0, delta=delta, finish_reason=finish)])
    frame.update(identity)
    frames = [frame]
    if usage:
        frames.append(dict(usage=dict(prompt_tokens=20, completion_tokens=tokens,
                                      total_tokens=20 + tokens), choices=[]))
    data = b"".join(b"data: " + g.serial(x) + b"\n\n" for x in frames)
    response = io.BytesIO(data + (b"data: [DONE]\n\n" if done else b""))
    response.status = 200
    response.getheader = {"content-type": "text/event-stream", "x-request-id": "fake"}.get
    return response


def tool(name="check", args="{}", index=0):
    return dict(id=f"call-{index}", index=index, type="function",
                function=dict(name=name, arguments=args))


def batch(*calls, **kw):
    return stream(dict(tool_calls=list(calls)), "tool_calls", **kw)


class Feedback(unittest.TestCase):
    def setUp(self):
        def replace(obj):
            obj.start()
            self.addCleanup(obj.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.audit = Path(tmp.name) / "audit"
        g.save(self.audit / "solver-start.json", dict(monotonic=time.monotonic()))
        self.host = SimpleNamespace(__file__=str(g.B / "host.py"), end_reason=lambda *a: None)
        replace(patch.dict(sys.modules, host=self.host))
        replace(patch.object(g.client,"decode",g.client.decode))
        replace(patch.multiple(g, _call=g._call, _respond=g._respond, _respond_one=g._respond_one,
                               _plan=dict(id="trial", turns=200), _bound=0., held=lambda: False))
        for key in ("_limit200_handlers", "_feedback_handlers"):
            replace(patch.object(g, key, None, create=True))
        limit200.install()
        install()
        install()
        replace(patch.object(g, "B", self.audit.parent))
        replace(patch.object(g, "_client", g.client, create=True))
        self.sent, self.queue = [], []
        sock = SimpleNamespace(getpeername=lambda: (g.client.route.PIN, 443), settimeout=lambda t: None)
        conn = SimpleNamespace(auto_open=False, sock=sock, close=lambda: None,
                               request=lambda *a: self.sent.append(json.loads(a[2])),
                               getresponse=lambda: self.queue.pop(0))
        proof = dict(peer=g.client.route.PIN, origins=[1, 2], fallback=False)
        replace(patch.object(g.client.route, "connect", return_value=(conn, proof)))
        replace(patch.multiple(g.client, token=lambda group: "fake-key", held=lambda: False, peak=lambda: 1))
        self.state = g._state(7200)
        self.job = dict(experiment="trial", arm="high", wall=7200, phase="formal", task="x", id="fork", point='p', benchmark='swegym', repeat=0, attempt=1)
        self.q = dict(role="solver", number=1, max_tokens=16384,
                      messages=[dict(role="user", content="task")],
                      tools=[dict(type="function", function=dict(name=k)) for k in ("check", "read")])

        msg={k:self.q[k] for k in ('max_tokens','tools','messages')}
        replace(patch.object(g,'_inputs',{'p/high':g.sha(g.serial(msg))}))

    def test_no_wrong_initial(self):
        self.q['messages'][0]['content']='drift'
        with self.assertRaisesRegex(RuntimeError,'first request drift'):
            self.ask()
        self.assertFalse(self.sent)

    def test_no_wrong_fingerprint(self):
        with self.assertRaisesRegex(RuntimeError,'fingerprint'):
            self.ask(stream(dict(content="answer"),system_fingerprint="changed"))
        self.assertEqual(len(self.sent),1)
        self.assertTrue((self.audit.parent/'HOLD').is_file())

    def ask(self, *responses):
        self.queue.extend(responses)
        return g._respond(self.job, self.audit, False, self.state, self.q)

    def events(self, kind):
        return [row for row in map(json.loads, (self.audit / "host-ledger.jsonl").read_bytes().splitlines())
                if row["event"] == kind]

    def test_rejected_batch_and_repeated_malformed_turns(self):
        bad = lambda: batch(tool(args='{"missing":'))
        result = self.ask(batch(tool(), tool("yield_function?", index=1)), bad(), bad(),
                          stream({}, tokens=1), stream(dict(content="partial"), "length"),
                          batch(tool(args="[]")), batch(tool("read")))
        self.assertEqual([c["function"]["name"] for c in result["calls"]], ["read"])
        self.assertEqual([self.state[k] for k in ("decisions", "count", "tokens")], [7, 7, 165])
        self.assertEqual(len(self.state["seen"]), 7)
        self.assertAlmostEqual(self.state["spent"], (20*7+4*25)/1e6)
        self.assertEqual([r["step"] for r in self.events("request")], list(range(7)))
        rejected = self.events("decision_feedback")
        self.assertEqual([r["from_uid"] for r in rejected], [r["uid"] for r in self.events("error")])
        self.assertEqual([r["reason"] for r in rejected], ["invalid tool", "invalid_tool_json",
                         "invalid_tool_json", "empty completion", "output_limit", "invalid tool arguments"])
        self.assertEqual(len({g.sha(g.serial(s)) for s in self.sent}), 7)
        for s in self.sent[1:]:
            self.assertEqual((s["temperature"], s["max_tokens"], s["tools"]), (1.3, 16384, self.q["tools"]))
            self.assertEqual(s["messages"][:-1], self.q["messages"])
            self.assertIn("check, read", s["messages"][-1]["content"])
            self.assertNotIn("yield_function", s["messages"][-1]["content"])

    def test_turn_limit_and_original_scoring(self):
        self.state.update(count=198, decisions=198, seen=set(range(2, 200)))
        with self.assertRaisesRegex(g.Limit, "solver_turns"):
            self.ask(stream({}), stream({}))
        meter = dict(solver=self.state["decisions"], logical=len(self.state["seen"]),
                     physical=self.state["count"], failed=False, offline=False, limit="solver_turns")
        self.assertEqual(self.host.end_reason(meter, 1, 5, [], 0, False), "solver_turns")
        self.assertEqual(len(self.sent), 2)

    def test_final_valid_batch_and_lower_temperature(self):
        self.job["arm"] = "delta_v4"
        self.state.update(count=198, decisions=198)
        self.assertEqual(len(self.ask(stream({}), batch(tool()))["calls"]), 1)
        self.assertEqual([s["temperature"] for s in self.sent], [1.2, 1.2])
        with self.assertRaisesRegex(g.Limit, "solver_turns"):
            self.ask()

    def test_physical_cap(self):
        self.state["count"] = 399
        with self.assertRaisesRegex(g.Limit, "physical_requests"):
            self.ask(stream({}))
        self.assertEqual(len(self.sent), 1)

    def test_tools_and_wall(self):
        g.save(self.audit / "solver-start.json", dict(monotonic=time.monotonic()-7201))
        with self.assertRaisesRegex(g.Limit, "wall"):
            self.ask()
        g.save(self.audit / "solver-start.json", dict(monotonic=time.monotonic()))
        (self.audit / "device").mkdir()
        (self.audit / "device/tools.jsonl").write_bytes(b"{}\n"*600)
        with self.assertRaisesRegex(g.Limit, "tools"):
            self.ask()
        self.assertFalse(self.sent)

    def test_do_not_convert_untrusted_responses(self):
        for i, resp in enumerate([stream({}, model="another"), stream({}, temperature=.4),
                                  stream(dict(reasoning="hidden")), stream({}, done=False),
                                  stream({}, usage=False), stream({}, tokens=16385),
                                  batch(tool(args="{"), done=False), stream({}, "length", usage=False)]):
            with self.subTest(i=i), self.assertRaises(RuntimeError):
                self.q["number"] = i+1
                self.ask(resp)
            self.assertEqual(len(self.sent), i+1)
        self.assertFalse(self.events("decision_feedback"))

    def test_explicit_zero_has_prompt_usage_only(self):
        frame=stream({},tokens=0)
        zero=io.BytesIO(frame.read().replace(b'"completion_tokens":0',b'"completion_tokens":0,"prompt_cache_hit_tokens":15,"prompt_cache_miss_tokens":5'))
        zero.status=200
        zero.getheader=frame.getheader
        self.ask(zero,batch(tool()))
        self.assertEqual(self.state["tokens"],44)
        self.assertEqual(self.state["decisions"],2)
        self.assertEqual(len(self.events("decision_feedback")),1)
        self.assertEqual(self.events("error")[0]["error"],"empty completion")
        self.assertAlmostEqual(self.state["spent"],(5+15*.02+20+4*4)/1e6)
        stored=[json.loads(x) for x in (self.audit.parent/"physical.jsonl").read_bytes().splitlines()]
        self.assertEqual(stored[1]['tokens'],20)
        self.assertFalse(stored[1]['unknown'])
        self.assertTrue(stored[1]['explicit_zero'])

    def test_ambiguous_usage_not_replayed(self):
        for i,x in enumerate([stream({},tokens=0),stream({},usage=False),stream({},done=False,tokens=0)]):
            self.q["number"]=i+1
            with self.assertRaises(RuntimeError):self.ask(x)
            self.assertEqual(len(self.sent),i+1)
        self.assertFalse(self.events("decision_feedback"))

    def test_compaction_is_not_a_solver_turn(self):
        self.q["role"] = "compaction"
        self.state.update(count=197, decisions=145)
        result=self.ask(stream(dict(content="partial"),"length",tokens=16384),
                        stream(dict(content="partial again"),"length",tokens=16384),
                        stream(dict(content="summary")))
        self.assertEqual(result["content"],"summary")
        self.assertEqual(self.state["decisions"],145)
        self.assertEqual(self.state["count"],200)
        self.assertEqual([x['temperature'] for x in self.sent], [.3,.3,.3])
        self.assertEqual(self.state["tokens"],2*16384+60+4)
        self.assertEqual(len(self.events("compaction_feedback")),2)
        self.assertFalse(self.events("decision_feedback"))
        self.assertEqual(len(self.state["seen"]),3)
        for row in self.sent[1:]:
            self.assertEqual(row['messages'][:-1],self.q['messages'])
            self.assertEqual(row['tools'],self.q['tools'])
            self.assertNotIn("partial",str(row['messages']))
        self.q.update(role="solver",number=2)
        self.ask(stream({}),batch(tool("check")))
        self.assertEqual(self.state["decisions"],147)
        self.assertEqual(self.state["count"],202)
        self.assertEqual(len(self.state["seen"]),5)

    def test_last_allowed_compaction_charged_once(self):
        self.state.update(count=399,decisions=199)
        self.q["role"]="compaction"
        with self.assertRaisesRegex(g.Limit,"physical_requests"):
            self.ask(stream(dict(content="truncated"),"length",tokens=16384))
        self.assertEqual((self.state["decisions"],self.state["count"]),(199,400))
        self.assertEqual(len(self.sent),1)

    def test_non_solver_unchanged(self):
        self.q["role"] = "planner"
        with self.assertRaisesRegex(RuntimeError, "empty completion"):
            self.ask(stream({}))
        self.assertEqual(self.state["decisions"], 0)
        self.assertEqual([s["temperature"] for s in self.sent], [g.AUX])
        self.assertFalse(self.events("decision_feedback"))
