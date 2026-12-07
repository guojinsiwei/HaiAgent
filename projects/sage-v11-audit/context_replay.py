"""Replay Planner/Solver memory selection over the 30 officially graded v10 traces."""
import hashlib
import inspect
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]
sys.path.insert(0, str(WORK / "SAGE_v6/experiments"))
from server_command import run


def replay(sources):
    from collections import Counter
    from hashlib import sha256
    import json
    from pathlib import Path
    import sys
    import types

    methods = {}
    for version, files in sources.items():
        module = types.ModuleType("replay_" + version)
        sys.modules[module.__name__] = module
        for source in files.values():
            exec(source, module.__dict__)
        methods[version] = module

    root = Path("/data/share/lizh639/sage-v9-v10-wz7-paired30-20261206/v10/test")
    rows = []
    total = Counter({v + "_" + name: 0 for v in methods
                     for name in ("old_monitor_in_current_slot", "past_probe_as_next")})
    for task in sorted(root.iterdir()):
        case = sorted(task.glob("attempt-*"))[-1]
        grade = json.loads((case / "grade.json").read_bytes())
        assert grade["status"] == "graded" and grade["wz7_cleanup_verified"] and grade["task_id"] == task.name
        memory = {v: m.TaskMemory() for v, m in methods.items()}
        trace = (case / "events.jsonl").read_bytes()
        counts = Counter()
        frames = {}
        step, last_monitor, points = 0, {}, []
        for line in trace.splitlines():
            e = json.loads(line)
            kind = e["event"]
            if kind in {"effect", "memory_observation", "memory_route_rejected"}:
                digest = e["frame"]
                if digest not in frames:
                    png = (case / (digest + ".png")).read_bytes()
                    assert sha256(png).hexdigest() == digest
                    frames[digest] = png
                if kind == "effect":
                    step += 1
                    for m in memory.values():
                        m.record_effect(step, digest, e["action"], frames[digest])
                elif kind == "memory_observation":
                    last_monitor = e["observation"]
                    for m in memory.values():
                        m.record_monitor(e["step"], digest, last_monitor, frames[digest])
                else:
                    for m in memory.values():
                        m.record_failure(e["step"], digest, e["reason"], e["route"], frames[digest])
            if kind == "checkpoints":
                points = [{k: p[k] for k in ("item", "status", "evidence")} for p in e["items"]]
            if kind != "request" or e["role"] not in ("planner", "solver"):
                continue
            counts["requests"] += 1
            digest = e["frames"][-1]
            state = dict(e["state"], checkpoints=points, monitor=last_monitor)
            state.pop("episode_memory")
            for version, module in methods.items():
                m = memory[version]
                packet = module.with_memory(e["role"], state, m, step=step, frame_id=digest)
                if version == "v10":
                    assert packet == e["state"], (task.name, e["number"])
                current = m.latest_monitor_source == (step, digest)
                if not current and packet["monitor"].get("evidence"):
                    counts[version + "_old_monitor_in_current_slot"] += 1
                active_probe = last_monitor.get("probe", {}) if current else {}
                # Labels and routes are excerpted for transport. Compare the same
                # representation to distinguish a renewed probe from a past one.
                active = (module._excerpt(active_probe.get("question", "").strip(), 160),
                          module._excerpt(active_probe.get("route", "").strip(), 200))
                if any("next_check" in row and (row["label"], row["route"]) != active
                       for row in packet["episode_memory"]["records"] if row["kind"] == "probe"):
                    counts[version + "_past_probe_as_next"] += 1
        rows.append(dict(task=task.name, sha256=sha256(trace).hexdigest(), counts=dict(counts)))
        total.update(counts)
    assert len(rows) == 30
    return dict(total=dict(total), cases=rows)


if __name__ == "__main__":
    sources = {v: {n: (WORK / ("SAGE_" + v) / "src" / ("sage" + v[1:]) / n).read_text(encoding="utf-8")
                   for n in ("memory.py", "context.py")} for v in ("v10", "v11")}
    code = inspect.getsource(replay) + "\nimport json,sys\nprint(json.dumps(replay(json.load(sys.stdin))))"
    result = json.loads(run(code, json.dumps(sources), timeout=150))
    result["sources"] = {v: {n: hashlib.sha256(s.encode()).hexdigest() for n, s in files.items()}
                         for v, files in sources.items()}
    (HERE / "context-replay.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(result["total"])
