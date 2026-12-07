"""Audit the action-budget boundary of the released v9 wheel against pinned WZ7 events."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import inspect
import json
from pathlib import Path
import sys
from unittest.mock import Mock
from zipfile import ZipFile

from PIL import Image

HERE = Path(__file__).resolve().parent
V9 = HERE.parents[1]
WORK = V9.parent
RECEIPT = json.loads((V9 / "audit/validation.json").read_bytes())
WHEEL = V9 / "dist" / RECEIPT["wheel"]
sys.path[:0] = [str(WHEEL), str(WORK / "SAGE_v6/experiments"), str(WORK / "SAGE_v8/src")]
from sage9 import Graph, Reply, Settings
from sage9.runtime import Episode
from sage9.session import Halt
from sage9.client import OpenCUAClient as V9Client
from sage8.client import OpenCUAClient as V8Client
from server_command import run


def collect(cases):
    from collections import Counter
    from hashlib import sha256
    import json
    from pathlib import Path
    import struct

    base = Path("/data/share/lizh639")
    root = base / "sage-v8-semantic-frozen66-20261206/test"
    inspected = []
    selected = []
    for case in cases:
        out = root / case["task"] / case["attempt"]
        assert sha256((out / "grade.json").read_bytes()).hexdigest() == case["grade_sha256"]
        raw = (out / "events.jsonl").read_bytes()
        assert sha256(raw).hexdigest() == case["events_sha256"]
        events = list(map(json.loads, raw.splitlines()))
        limit = events[0]["settings"]["max_actions"]
        step = 0
        batches = 0
        too_long = []
        requests = Counter()
        source = None
        frames = {}
        for e in events:
            kind = e["event"]
            if kind == "effect":
                step += 1
            elif kind == "request":
                requests[e["role"]] += 1
                if e["role"] == "solver":
                    frames[e["number"]] = e["frames"][0]
            elif kind == "reply" and e["role"] == "solver":
                source = e
            elif kind == "action_sequence":
                batches += 1
                if len(e["actions"]) > limit - step:
                    too_long.append(dict(step=step, length=len(e["actions"]), remaining=limit-step))
            elif kind == "sequence_cancelled" and e.get("reason") == "action_limit":
                if case["task"][:8] in {"00fa164e", "48c46dc7"}:
                    n = source["number"]
                    with (out / (frames[n] + ".png")).open("rb") as stream:
                        header = stream.read(24)
                    assert header[:8] == b"\x89PNG\r\n\x1a\n" and source["finish"] == "stop"
                    selected.append(dict(task=case["task"], text=source["text"], request=n,
                                         size=struct.unpack(">II", header[16:24]), step=too_long[-1]["step"],
                                         cap=limit, kinds=[a["kind"] for a in e["remaining"]]))
        cancelled = [e for e in events if e["event"] == "sequence_cancelled" and e.get("reason") == "action_limit"]
        inspected.append(dict(task=case["task"], status=case["episode_status"], historical_score=case["score"],
                              actions=step, cap=limit, batches=batches, too_long=too_long, requests=requests,
                              cancelled_tail=sum(len(e["remaining"]) for e in cancelled)))
    names = sorted(p.name for p in base.iterdir() if "sage" in p.name.lower() and "v9" in p.name.lower())
    return dict(rows=inspected, selected=selected, wz7_v9_named_projects=names)


def replay_tail(case):
    # Replay only the controller boundary. Keep the historic Solver literal and original pixel dimensions.
    image = BytesIO()
    Image.new("1", case["size"]).save(image, format="PNG")
    desktop = Mock(spec=["execute", "observe"])
    desktop.observe.return_value = image.getvalue()
    model = Mock(spec=["complete"])
    model.complete.side_effect = [Reply('{"obligations":["finish"],"constraints":[]}', 1, 1),
                                  Reply("Finish the requested operation.", 1, 1), Reply(case["text"], 1, 1)]
    episode = Episode("Finish the requested operation.", desktop, model, Graph(), Settings(max_actions=case["cap"]), None)
    episode.result.actions = case["step"]
    try:
        episode.execute()
    except Halt as stop:
        assert stop.status == "action_limit"
    else:
        raise AssertionError("Expected the real controller budget to be exhausted")
    request = [call.args for call in model.complete.call_args_list if call.args[0] == "solver"]
    assert len(request) == 1 and request[0][1]["remaining_gui_actions"] == case["cap"] - case["step"]
    tail = [a.kind for a in episode.pending]
    assert tail == case["kinds"]
    executed = [call.args[0] for call in desktop.execute.call_args_list]
    assert len(executed) == case["cap"] - case["step"]
    return dict(task=case["task"], original_request=case["request"], step=case["step"],
                original_reply_sha256=sha256(case["text"].encode()).hexdigest(),
                shown_budget=request[0][1]["remaining_gui_actions"], executed=[a.kind for a in executed],
                executed_keys=[a.args.get("key") or a.args.get("keys") for a in executed],
                limit_cancelled=tail, critic_calls=episode.result.role_calls.get("critic", 0))


def system_lengths(client_type):
    # Exercise the real serializer with a local transport stub.
    result = {}
    for role in ("solver", "planner"):
        transport = Mock()
        response = transport.chat.completions.create.return_value
        response.choices = [Mock(finish_reason="stop", message=Mock(content="unused"))]
        response.usage = Mock(prompt_tokens=0, completion_tokens=0)
        client_type(base_url="offline", api_key="offline", client=transport).complete(role, {}, [])
        messages = transport.chat.completions.create.call_args.kwargs["messages"]
        result[role] = len(messages[0]["content"].encode())
    return result


def queued_repeat_control():
    """A six-action queue against an unchanged, synthetic screen tests the dispatch boundary."""
    stream = BytesIO()
    Image.new("RGB", (16, 16), "white").save(stream, format="PNG")
    desktop = Mock(spec=["execute", "observe"])
    desktop.observe.return_value = stream.getvalue()
    model = Mock(spec=["complete"])
    model.complete.side_effect = [Reply('{"obligations":["select"],"constraints":[]}', 1, 1),
                                  Reply("Select the control.", 1, 1),
                                  Reply("\n".join(["pyautogui.click(4, 4)"] * 6), 1, 1)]
    episode = Episode("Select a control", desktop, model, Graph(), Settings(max_actions=6), None)
    try:
        episode.execute()
    except Halt as stop:
        assert stop.status == "action_limit"
    actions = [c.args[0] for c in desktop.execute.call_args_list]
    assert len(actions) == 6 and all(a.kind == "click" and a == actions[0] for a in actions)
    assert episode.result.role_calls == {"converter": 1, "planner": 1, "solver": 1}
    return dict(repeated_identical_queued_clicks_delivered=len(actions), monitor_requests=0,
                unique_screens=1, transport="synthetic fixed screen; in-memory action recorder")


def main():
    assert sha256(WHEEL.read_bytes()).hexdigest() == RECEIPT["wheel_sha256"]
    with ZipFile(WHEEL) as package:
        assert all(sha256(package.read(n)).hexdigest() == h for n, h in RECEIPT["source_modules"].items())
    final = json.loads((WORK / "SAGE_v8/runs/wz7-frozen66-20261206/final-results.json").read_bytes())
    paired = json.loads((V9 / "audit/paired-trajectory-audit.json").read_bytes())["rows"]
    pairs = {r["task_id"]: r for r in paired}
    cases = [{**row, "events_sha256": pairs[row["task"]]["v8"]["events_sha256"]} for row in final["rows"]]
    payload = run(inspect.getsource(collect) + "\nimport json,sys\nprint(json.dumps(collect(json.load(sys.stdin))))",
                  json.dumps(cases), timeout=120)
    result = json.loads(payload)
    examples = result.pop("selected")
    assert len(examples) == 2 and len(result["rows"]) == 66
    result["wheel_sha256"] = RECEIPT["wheel_sha256"]
    result["queued_repeat_control"] = queued_repeat_control()
    result["replayed_real_solver_proposals_on_stub_desktop"] = [replay_tail(e) for e in examples]
    limits = [r for r in result["rows"] if r["status"] == "action_limit"]
    result["action_limit"] = dict(tasks=len(limits), with_cancelled_tail=sum(bool(r["cancelled_tail"]) for r in limits),
                                  pending_actions_at_limit=sum(r["cancelled_tail"] for r in limits),
                                  full=sum(r["historical_score"] == 1 for r in limits))
    counts = sum((Counter(r["requests"]) for r in result["rows"]), Counter())
    context = json.loads((V9 / "audit/context_replay.json").read_bytes())["groups"]["all"]
    costs = {}
    for key, client in [("v8", V8Client), ("v9", V9Client)]:
        per_role = system_lengths(client)
        state = context[key + "_client_state_text_utf8"]
        systems = sum(counts[role] * size for role, size in per_role.items())
        costs[key] = dict(state=state, default_system=systems, combined=state + systems)
    result["planner_solver_utf8"] = dict(scope="Fixed v8 schedule; standard clients' ordinary system instructions + "
        "actual projected state text. Excludes changed decisions, retries, images, labels and wrappers; no billed usage.",
        planner=counts["planner"], solver=counts["solver"], totals=costs)
    (HERE / "delivery.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k != "rows"}, indent=2))


if __name__ == "__main__":
    main()
