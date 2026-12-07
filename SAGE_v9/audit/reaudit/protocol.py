"""Audit format recovery on recorded v8 replies, including the historical second proposals.

The replay uses the frozen observations, no real desktop or model; only IDs, counts and
protocol classifications cross the WZ7 boundary. Run from a checkout with read access.
"""
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "SAGE_v6/experiments"))
from server_command import run

REMOTE = r'''
import ast, base64, hashlib, json, re, struct, sys, types
from collections import Counter
from dataclasses import asdict
from io import BytesIO
from pathlib import Path
from PIL import Image

data = json.load(sys.stdin)
r = Path("/data/share/lizh639/sage-v8-semantic-frozen66-20261206")
ref = r.parent / "sage-v4-v5-learning-step8-20261125"
sys.path[:0] = [str(r/"src"), str(ref)]
from sage8 import actions as old
from shared_gui import install_action_validation, protect_gui_commands
pkg = types.ModuleType("sage9")
pkg.__path__ = []
sys.modules["sage9"] = pkg
# OSWorldEnvironment itself uses neither of these imports. Its unused grade/run path stays dormant.
import sage8.runtime, sage8.records
sys.modules["sage9.runtime"] = sage8.runtime
sys.modules["sage9.records"] = sage8.records
for name in ("core", "actions", "roles", "maintenance", "osworld"):
    mod = types.ModuleType("sage9." + name)
    mod.__package__ = "sage9"
    sys.modules[mod.__name__] = mod
    code = data["sources"][name]
    exec(compile(code, name, "exec"), mod.__dict__)
from sage9 import actions as new, core, roles, maintenance
for version in ("sage8", "sage9"):
    install_action_validation(package=version)

def decode(fn, *args, **kw):
    try:
        return fn(*args, **kw), None
    except (ValueError, TypeError, KeyError) as e:
        return None, str(e).split(":", 1)[0][:100]

def monitor(text, state):
    val = roles.normalize_reply("monitor", core.monitor_object(text), state)
    roles.validate_memory_monitor(val)
    return val

sizes = {}
rows = []
for case in data["manifest"]:
    folder = r / "test" / case["task"] / case["attempt"]
    raw_events = (folder / "events.jsonl").read_bytes()
    assert hashlib.sha256(raw_events).hexdigest() == case["events_sha256"]
    events = [json.loads(line) for line in raw_events.splitlines()]
    requests = {e["number"]: e for e in events if e["event"] == "request"}
    replies = {e["number"]: e for e in events if e["event"] == "reply"}
    invalids = {e["source_request"] for e in events if e["event"] == "invalid_action" and "source_request" in e}
    initial_monitor_rejects = {e["source_request"] for e in events if e["event"] == "invalid_role_reply" and e["role"] == "monitor"}
    monitor_repaired = {e["source_request"] for e in events if e["event"] == "repair_role_accepted" and e["role"] == "monitor"}
    row = dict(task=case["task"], pair=case["pair"], v8_score=case["score"], v8_end=case["end"],
               monitor=[], solver=[], second_proposals=[])
    for i, e in enumerate(events):
        if e["event"] != "reply" or e["role"] not in ("solver", "monitor"):
            continue
        n = e["number"]
        req = requests[n]
        text = e["text"] if e["finish"] == "stop" else ""
        if e["role"] == "monitor":
            if n in initial_monitor_rejects:
                val, reason = decode(monitor, text, req["state"])
                upcoming = next((f for f in events[i+1:] if
                                 f["event"] in {"observation", "dispatch", "end", "memory_observation"} or
                                 (f["event"]=="request" and f["role"]!="repair")), None)
                nxt_monitor = (upcoming["number"] if upcoming and upcoming["event"]=="request"
                               and upcoming["role"]=="monitor" and upcoming["frames"]==req["frames"] else None)
                row["monitor"].append(dict(request=n, new_direct=val is not None,
                                           v8_repaired_same_reply=n in monitor_repaired,
                                           next_same_frame_monitor=nxt_monitor,
                                           next_same_frame_monitor_v8_delivered=nxt_monitor is not None and (
                                               nxt_monitor not in initial_monitor_rejects or nxt_monitor in monitor_repaired),
                                           new_reject_reason=reason))
            continue
        frame = req["frames"][0]
        with (folder / (frame + ".png")).open("rb") as f:
            header = f.read(24)
        assert header[:8] == b"\x89PNG\r\n\x1a\n"
        size = struct.unpack(">II",header[16:24])
        if size not in sizes:
            buf = BytesIO()
            Image.new("1",size).save(buf,format="PNG")
            sizes[size] = buf.getvalue()
        png = sizes[size]
        seq8,_ = decode(old.parse_sequence, text, png)
        seq9,reason = decode(new.parse_sequence, text, png, extended=True)
        assert (seq8 is None) == (n in invalids)
        if seq8 is not None:
            assert [asdict(a) for a in seq8] == [asdict(a) for a in seq9]
            continue
        rec,_ = decode(maintenance.recovery_intent, text, png)
        first = dict(request=n, new_direct=seq9 is not None, new_reject_reason=reason,
                     new_actions=[a.kind for a in seq9 or []],
                     certifiable_for_format_repair=rec is not None)
        row["solver"].append(first)
        if seq9 is not None:
            continue
        stop = next((f for f in events[i+1:] if
                     f["event"] in {"observation","dispatch","end","repair_accepted","repeat_blocked","effect"} or
                     (f["event"]=="request" and f["role"]!="repair")),None)
        if not stop or stop["event"]!="request" or stop["role"]!="solver":
            continue
        assert req["frames"] == stop["frames"]
        if stop["number"] not in replies:
            continue
        nxt = replies[stop["number"]]
        assert "complete python code block" in stop["state"]["feedback"]
        second = nxt["text"] if nxt["finish"]=="stop" else ""
        normal,_ = decode(old.parse_sequence,second,png)
        strict,_ = decode(new.single_action_retry,second,png)
        if normal is None:
            sequence_shape = "invalid"
        elif len(normal)>1:
            sequence_shape = "multiple_gui_actions"
        elif normal[0].kind in {"done","blocked"}:
            sequence_shape = "terminal_claim"
        else:
            sequence_shape = "one_gui_action"
        fences = re.findall(r"```([^\n]*)\n(.*?)```", second, re.S)
        # A single code block whose literal body also parses to exactly the same action,
        # with no other code fence or explicit GUI command outside that block.
        fenced_single = False
        if len(fences)==1 and second.count("```")==2 and len(normal or [])==1:
            tag, code = fences[0]
            body, _ = decode(new.parse_sequence,code,png,extended=True)
            outside = second.split("```")
            explicit_others = re.search(r"(?:pyautogui|computer|time)\s*\.|\{",outside[0]+outside[-1])
            fenced_single = tag.strip().lower() in {"python","py",""} and explicit_others is None and (
                [asdict(a) for a in body or []]==[asdict(a) for a in normal])
        row["second_proposals"].append(dict(first=n, second=nxt["number"], v8_direct=normal is not None,
                                             v9_strict_direct=strict is not None, new_first_certifiable=rec is not None,
                                             v8_sequence_shape=sequence_shape, v8_action_kinds=[a.kind for a in normal or []],
                                             one_fenced_literal_python=fenced_single))
    rows.append(row)
from sage9.osworld import OSWorldEnvironment
class Sentinel:
    action_space = "pyautogui"
    def __init__(self):
        self.controller = self
        self.backend_calls, self.steps = [], []
    def execute_python_command(self, envelope):
        # Inspect the original wrapper's envelope without evaluating any GUI command.
        literal, = [ast.literal_eval(x.args[0]) for x in ast.walk(ast.parse(envelope))
                    if isinstance(x,ast.Call) and isinstance(x.func,ast.Attribute) and x.func.attr=="b64decode"]
        self.backend_calls.append(base64.b64decode(literal, validate=True).decode())
        return {"status":"success","returncode":0}
    def step(self,command,pause=None):
        self.steps.append({"command":command,"pause":pause})
        if command!="WAIT":
            self.controller.execute_python_command(command)
        return {"screenshot":png},0,False,{}
desk = protect_gui_commands(Sentinel())
adapter = OSWorldEnvironment(desk, {"screenshot":png})
for literal in ("pyautogui.click(12,18,button='middle')", "computer.wait(seconds=2)"):
    action, = new.parse_sequence(literal,png,extended=True)
    adapter.execute(action)
assert desk.backend_calls==["pyautogui.click(12,18,button='middle')"]
assert desk.steps==[dict(command=desk.backend_calls[0],pause=None),dict(command="WAIT",pause=1.0)]
print(json.dumps(dict(shared_gui_sha256=hashlib.sha256((ref/"shared_gui.py").read_bytes()).hexdigest(),rows=rows,
                      adapter_boundary=dict(steps=desk.steps,protected_payloads_at_stub_controller=desk.backend_calls,
                                            native_guest_started=False,real_command_sent=False))))
'''

def main():
    audit = HERE.parent
    paired = json.loads((audit/"paired-trajectory-audit.json").read_bytes())["rows"]
    final = json.loads((ROOT/"SAGE_v8/runs/wz7-frozen66-20261206/final-results.json").read_bytes())
    attempts = {r["task"]: r["attempt"] for r in final["rows"]}
    cases = [dict(task=r["task_id"], attempt=attempts[r["task_id"]], pair=r["pair"], score=r["v8"]["score"],
                  events_sha256=r["v8"]["events_sha256"], end=r["v8"]["episode_status"]) for r in paired]
    src = audit.parent / "src/sage9"
    sources = {name:(src/f"{name}.py").read_text(encoding="utf-8") for name in ("core","actions","roles","maintenance","osworld")}
    python = "/data/share/lizh639/sage-3.0.3-zhb186-20261120/.venv/bin/python"
    command = f"import os; os.execv({python!r}, [{python!r}, '-B', '-c', {REMOTE!r}])"
    result = json.loads(run(command, json.dumps(dict(sources=sources,manifest=cases)),timeout=160))
    rows = result["rows"]
    def select(kind, test):
        items = [(r["task"], e) for r in rows for e in r[kind] if test(e)]
        return dict(requests=len(items), tasks=len({t for t,_ in items}))
    metrics = {}
    for kind in ("monitor","solver"):
        metrics[kind] = dict(v8_rejected=select(kind,lambda e:True),
                             v9_newly_direct=select(kind,lambda e:e["new_direct"]),
                             v9_still_rejects=select(kind,lambda e:not e["new_direct"]))
    metrics["monitor"]["newly_direct_previous_repair_accepted"] = select("monitor", lambda e:e["new_direct"] and e["v8_repaired_same_reply"])
    metrics["monitor"]["newly_direct_v8_redid_then_delivered"] = select("monitor", lambda e:e["new_direct"] and not e["v8_repaired_same_reply"] and e["next_same_frame_monitor_v8_delivered"])
    metrics["solver"]["v9_still_rejects_certifiable_for_repair"] = select("solver", lambda e:not e["new_direct"] and e["certifiable_for_format_repair"])
    metrics["solver"]["v9_still_rejects_uncertifiable"] = select("solver", lambda e:not e["new_direct"] and not e["certifiable_for_format_repair"])
    metrics["retry"] = dict(same_frame_second=select("second_proposals", lambda e:True),
                            v8_direct=select("second_proposals",lambda e:e["v8_direct"]),
                            v9_strict_direct=select("second_proposals",lambda e:e["v9_strict_direct"]),
                            old_pass_new_strict_fail_uncertifiable_first=select("second_proposals",lambda e:e["v8_direct"] and not e["v9_strict_direct"] and not e["new_first_certifiable"]))
    metrics["monitor"]["still_rejected_reasons"] = Counter(e["new_reject_reason"] for r in rows for e in r["monitor"] if not e["new_direct"])
    metrics["retry"]["v8_direct_shapes"] = Counter(e["v8_sequence_shape"] for r in rows for e in r["second_proposals"] if e["v8_direct"])
    metrics["retry"]["one_clean_fenced_python_nonterminal"] = select("second_proposals", lambda e:e["v8_sequence_shape"]=="one_gui_action" and e["one_fenced_literal_python"])
    result.update(metrics=metrics, v9_sources={n:sha256(t.encode()).hexdigest() for n,t in sources.items()},
        scope="66 selected v8 traces; a second proposal follows an invalid reply with no intervening dispatch, observation or accepted action. It was prompted by v8 for Python syntax. Checking its literal text with v9 strict retry measures format compatibility, not the outcome of a newly prompted model.")
    (HERE/"protocol.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(metrics,indent=2))

if __name__=="__main__":
    main()
