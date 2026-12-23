"""Recount matched historical HLD proposal sessions. Pure local reads, no replay."""
from pathlib import Path
import collections
import hashlib
import json

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2] / "HLD_cli/verification/recent-trajectory-audit-20261202/corpus"
# This is an explicit narrow historical slice. Never read a task outside the list.
ALLOW = {"fix-git", "train-fasttext", "extract-moves-from-video", "db-wal-recovery",
         "gcode-to-text", "make-doom-for-mips"}


def digest(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def canonical(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=True, allow_nan=False)


def lines(path):
    with path.open(encoding="utf-8") as src:
        for number, line in enumerate(src, 1):
            if line.strip():
                yield number, json.loads(line)


def extract(path, request_line, response_line):
    events = dict(lines(path))
    req, rep = events[request_line], events[response_line]
    assert req["sessionId"] == rep["sessionId"] and req["session"] == rep["session"]
    out = json.loads(rep["output"])
    proposed = out["new_routes"]
    end = next((n for n, e in events.items() if n > response_line and
                e.get("role") == "semantic_planner" and e["event"] == "role_request"), len(events)+1)
    segment = [(n, e) for n, e in events.items() if response_line < n < end and e.get("session")==req["session"]]
    selected_line, selected = next((n, e) for n, e in segment if e["event"] == "semantic_route_selected")
    assert selected["trigger"]["kind"] == "initial" and selected["to"] == "D1"
    assert selected["proposed_ids"][0] == "D1" and len(proposed) == len(selected["proposed_ids"])
    action_line, action = next((n, e) for n, e in segment if n > selected_line and
                               e["event"] == "semantic_route_action" and e["route_id"] == selected["to"])
    live = path.parent.parent
    dsh_line, tool = next((n,t) for n,t in lines(live/"dsh.jsonl")
                          if t.get("callId")==action["callId"] and t["type"]=="tool_call")
    # Request within the role time window, not proof of backend identity.
    shapes = [(i, r) for i, r in lines(live/"route.jsonl") if r.get("event")=="request_shape" and
              req["time"] <= r["time"] <= rep["time"] and r.get("tool_count")==0]
    assert len(shapes)==1 and shapes[0][1]['model']==req['route']['model']
    shape = shapes[0][1]
    assert shape["temperature"]==req["route"]["temperature"] and shape["thinking"]=="disabled"
    assert shape["max_tokens"]==req["route"]["maxTokens"]
    response_line_route, response = next((i,r) for i,r in lines(live/"route.jsonl")
        if r.get("event")=="response" and r.get("attempt")==shape["attempt"])
    assert response["status"]==200
    assert not any(any(key in k.lower() for key in ("model","version","snapshot","fingerprint"))
                   for fn in ("route.jsonl","provider-events.jsonl") for _,evt in lines(live/fn)
                   if evt.get("event") in ("response","llm_identity") for k in evt)
    cmd = tool["input"]["command"]
    # Only the three public Git read commands reviewed with this record.
    assert digest(cmd)[:16] in {"c1e4bf092e48b423","fe9e4cef5185ef13","f6782a2e5ef6184d"}
    return dict(log=path.relative_to(ROOT).as_posix(), file_sha256=digest(path.read_bytes()),
                session=req["session"], requested_at=req["time"], request_line=request_line,
                response_line=response_line, shape_line=shapes[0][0], observed_request=shapes[0][1],
                output_sha256=digest(rep["output"]), choices=len(proposed), selected_line=selected_line,
                selected_id=selected["to"], action_line=action_line, tool_line=dsh_line,
                route_response_line=response_line_route, status=response["status"],
                returned_model=None, snapshot=None, model_version=None, fingerprint=None,
                first_associated_command=cmd, command_sha256=digest(cmd), hypothesis=proposed[0]["hypothesis"],
                mechanism=proposed[0]["mechanism"])


def run():
    seen_files, seen_requests = set(), set()
    groups, settings = collections.defaultdict(list), collections.Counter()
    totals = collections.Counter(files_repeated=0, copied_requests=0, same_session_repeats=0,
                                 missing_response=0, missing_session=0)
    by_task = collections.Counter()
    for f in sorted(ROOT.glob("*/jobs/*/*/agent/live/kz/*.jsonl")):
        task = f.parents[3].name.partition("__")[0]
        if task not in ALLOW or f.is_symlink():
            continue
        totals["files"] += 1
        file_hash = digest(f.read_bytes())
        if file_hash in seen_files:
            totals["files_repeated"] += 1
            continue
        seen_files.add(file_hash)
        entries = [(i,x) for i,x in lines(f) if x.get("role")=="semantic_planner"]
        responses = {(x.get("session"),x.get("sessionId")):i for i,x in entries if x["event"]=="role_response"}
        for i,x in entries:
            if x["event"]!="role_request":
                continue
            totals["planner_requests"] += 1
            mark=(x.get("session"), x.get("sessionId"))
            if not all(mark):
                totals["missing_session"] += 1
                continue
            if mark in seen_requests:
                totals["copied_requests"] += 1
                continue
            seen_requests.add(mark)
            settings[canonical(x["route"])] += 1
            by_task[task] += 1
            if mark not in responses or responses[mark] <= i:
                totals["missing_response"] += 1
                continue
            key=(task,canonical(x["route"]),digest(canonical([x["system"],x["payload"]])))
            if any(session == mark[0] for session, *_ in groups[key]):
                totals["same_session_repeats"] += 1
                continue
            groups[key].append((mark[0], f, i, responses[mark]))
    matched=[]
    for (task, route, input_hash), rows in groups.items():
        if len(rows)<2:
            continue
        assert len({r[1].parents[3].name for r in rows}) == len(rows)
        # Human-reviewed safe excerpts only. New groups need review before export.
        assert task=="fix-git" and input_hash.startswith("b3703c033c28e81e")
        entries=[extract(f,i,j) for _,f,i,j in rows]
        matched.append(dict(task=task, request_config=json.loads(route), input_sha256=input_hash,
                            different_outputs=len({r["output_sha256"] for r in entries}),
                            different_first_commands=len({r["command_sha256"] for r in entries}),
                            trials=entries))
    report=dict(corpus=ROOT.relative_to(HERE.parents[2]).as_posix(), allowed=sorted(ALLOW),
                planner_sessions=len({s for s,_ in seen_requests}),
                counts=dict(totals), unique_files=len(seen_files), by_task_requests=dict(by_task),
                request_settings=[dict(route=json.loads(k),count=n) for k,n in settings.items()],
                groups_with_responses=len(groups), matched_group_count=len(matched), matched=matched,
                limits=["Historical HLD trials with matching serialized planner inputs and requested settings.",
                        "No evidence of an identical backend snapshot, full wire payload or filesystem state.",
                        "Returned model, snapshot and backend fingerprint unavailable for the matched trials.",
                        "One requested temperature. No temperature or entropy effect identified.",
                        "D1 is local to each trial. Compare hypotheses and mechanisms, not IDs alone."])
    (HERE/"matched.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print({k:v for k,v in report.items() if k not in ("matched","limits")})


if __name__=="__main__":
    run()
