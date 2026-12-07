"""Read-only projection of v9 and v10 on hash-pinned, chronological WZ7 inputs."""
from collections import Counter
from hashlib import sha256
import ast
import inspect
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]
sys.path.insert(0, str(WORK / "SAGE_v6/experiments"))
from server_command import run


def replay(data):
    from collections import Counter
    from hashlib import sha256
    import ast
    import json
    from pathlib import Path
    import sys
    import types

    def load(arm, name):
        module = types.ModuleType(arm + "_" + name)
        sys.modules[module.__name__] = module
        exec(compile(data["sources"][arm][name], name, "exec"), module.__dict__)
        return module

    arms = {}
    for arm, sources in data["sources"].items():
        memory = load(arm, "memory")
        context = load(arm, "context")
        episode = next(n for n in ast.parse(sources["runtime"]).body if isinstance(n, ast.ClassDef) and n.name == "Episode")
        project = next(n for n in episode.body if isinstance(n, ast.FunctionDef) and n.name == "role_state")
        scope = {"with_memory": context.with_memory}
        exec(compile(ast.Module([project], []), arm, "exec"), scope)
        arms[arm] = memory.TaskMemory, scope["role_state"]

    root = Path("/data/share/lizh639/sage-v8-semantic-frozen66-20261206/test")
    rows = []
    for case in data["cases"]:
        out = root / case["task"] / case["attempt"]
        raw = (out / "events.jsonl").read_bytes()
        assert sha256(raw).hexdigest() == case["events_sha256"]
        assert sha256((out / "grade.json").read_bytes()).hexdigest() == case["grade_sha256"]
        memories = {arm: ctor() for arm, (ctor, _) in arms.items()}
        counts = {arm: Counter() for arm in arms}
        frame, step, points, observation, failure = None, 0, [], {}, None
        for e in map(json.loads, raw.splitlines()):
            event = e["event"]
            if event == "start":
                limit = e["settings"]["max_actions"]
            elif event == "observation":
                if frame != e["frame"]:
                    frame = e["frame"]
                    png = (out / (frame + ".png")).read_bytes()
                    assert sha256(png).hexdigest() == frame and png.startswith(b"\x89PNG\r\n\x1a\n")
            elif event == "effect":
                step += 1
                for memory in memories.values():
                    memory.record_effect(step, frame, e["action"], png)
            elif event == "memory_observation":
                assert e["frame"] == frame and e["step"] == step
                observation = e["observation"]
                for arm, memory in memories.items():
                    if "probe" in observation:
                        counts[arm]["open_opportunities"] += bool(open_refs[arm])
                        counts[arm]["open_shown_when_probed"] += bool(open_refs[arm] & shown[arm])
                    memory.record_monitor(step, frame, observation, png)
            elif event == "memory_route_rejected":
                failure = frame, e["route"]
                for memory in memories.values():
                    memory.record_failure(step, frame, e["reason"], e["route"], png)
            elif event == "checkpoints":
                points = [{k: p[k] for k in ("item", "status", "evidence")} for p in e["items"]]
            elif event == "request" and e["role"] in {"planner", "solver", "monitor"}:
                role = e["role"]
                state = {k: v for k, v in e["state"].items() if k not in {"episode_memory", "checkpoint_index"}}
                state["checkpoints"] = points
                if role != "monitor":
                    state["monitor"] = observation
                else:
                    open_refs, shown = {}, {}
                for arm, memory in memories.items():
                    c = counts[arm]
                    stub = types.SimpleNamespace(memory=memory, frame_id=frame,
                        result=types.SimpleNamespace(actions=step), settings=types.SimpleNamespace(max_actions=limit))
                    packet = arms[arm][1](stub, role, state)
                    recalled = packet["episode_memory"]
                    records = recalled["records"]
                    c[role + "_requests"] += 1
                    c[role + "_state_utf8"] += len(json.dumps(packet, ensure_ascii=False).encode())
                    if role == "monitor":
                        open_refs[arm] = {r.route_ref for r in memory._entries["probe"].values() if r.fact.status == "open"}
                        shown[arm] = {r["route_ref"] for r in records if r["kind"] == "probe"}
                        continue
                    if failure:
                        c["failure_visible"] += any(r["kind"] == "failure" and r["frame_id"] == failure[0]
                            and failure[1].startswith(r["route"].removesuffix("...")) for r in records)
                        c["failure_opportunities"] += 1
                    if memory.latest_monitor_source != (step, frame):
                        continue
                    probe = observation.get("probe")
                    if probe:
                        c["probe_opportunities"] += 1
                        c["probe_visible"] += any(r["kind"] == "probe" and r["status"] == probe["outcome"]
                            and probe["question"].startswith(r["label"].removesuffix("..."))
                            and probe["route"].startswith(r["route"].removesuffix("...")) for r in records)
                    targets = {(p["item"], p["status"]): p["evidence"] for p in observation.get("checkpoints", [])
                               if p["status"] in {"blocked", "pending"}}
                    if not targets:
                        continue
                    c["eligible"] += 1
                    c["items"] += len(targets)
                    group = recalled.get("current_evidence", {})
                    covered = full = 0
                    for (label, status), evidence in targets.items():
                        notes = [r["observation"] for r in records if r["kind"] == "checkpoint" and
                            r["status"] == status and r["frame_id"] == frame and label.startswith(r["label"].removesuffix("..."))]
                        if group.get("frame_id") == frame and group.get("step") == step and label in group.get(status, {}):
                            notes.append(group[status][label])
                        # Require matching substantive evidence, not just status, label and frame metadata.
                        covered += any(note and (note == evidence or (note.endswith("...") and len(note)>3
                                        and evidence.startswith(note[:-3]))) for note in notes)
                        full += evidence in notes
                    c["items_with_evidence"] += covered
                    c["items_with_verbatim_full_evidence"] += full
                    c["any_with_evidence"] += covered > 0
                    c["every_with_evidence"] += covered == len(targets)
                    c["every_with_verbatim_full_evidence"] += full == len(targets)
        rows.append(dict(task=case["task"], events_sha256=case["events_sha256"], counts=counts))
    return rows


def main():
    known = json.loads((WORK / "SAGE_v9/audit/context_replay.json").read_bytes())
    final = json.loads((WORK / "SAGE_v8/runs/wz7-frozen66-20261206/final-results.json").read_bytes())
    hashes = {r["task"]:r["events_sha256"] for r in known["rows"]}
    cases = [{**r, "events_sha256":hashes[r["task"]]} for r in final["rows"]]
    sources = {f"v{i}": {n:(WORK/f"SAGE_v{i}/src/sage{i}"/(n+".py")).read_text(encoding="utf-8")
                                for n in ("memory","context","runtime")} for i in (9,10)}
    script = inspect.getsource(replay) + "\nimport sys,json\nprint(json.dumps(replay(json.load(sys.stdin))))"
    rows = json.loads(run(script, json.dumps(dict(cases=cases,sources=sources)),timeout=240))
    totals = {a:sum((Counter(r["counts"][a]) for r in rows),Counter()) for a in sources}
    for a in totals:
        assert totals[a]["solver_requests"] + totals[a]["planner_requests"] == 1477
        assert totals[a]["items"] == 3567 and totals[a]["eligible"] == 1229
    assert totals["v9"]["planner_state_utf8"] + totals["v9"]["solver_state_utf8"] == 6159226
    report = dict(scope="Pinned v8 chronological events/images, v9 and v10 actual projected role state. "
        "Item coverage requires a literal evidence match or a marked, nonempty literal prefix at the current source. "
        "Verbatim metric requires the entire report evidence. Standard client JSON text only; no new model or GUI actions.",
        sources={arm:{n:sha256(s.encode()).hexdigest() for n,s in src.items()} for arm,src in sources.items()},
        role_state_ast_sha256={arm:role_state_digest(src["runtime"]) for arm, src in sources.items()},
        totals=totals,rows=rows)
    (HERE/"memory-replay.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(totals,indent=2))


def role_state_digest(runtime):
    episode = next(n for n in ast.parse(runtime).body if isinstance(n, ast.ClassDef) and n.name == "Episode")
    method = next(n for n in episode.body if isinstance(n, ast.FunctionDef) and n.name == "role_state")
    return sha256(ast.dump(method, include_attributes=False).encode()).hexdigest()


if __name__ == "__main__":
    main()
