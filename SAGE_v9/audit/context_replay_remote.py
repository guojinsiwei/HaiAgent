"""Read WZ7 events in order, project the next control packet, return only aggregate counts."""
from collections import Counter
import ast
from hashlib import sha256
import json
from pathlib import Path
import sys
import types


def size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())


def load_module(name, source):
    module = types.ModuleType(name)
    sys.modules[name] = module
    exec(compile(source, name, "exec"), module.__dict__)
    return module


def replay(source):
    context = load_module("control_context_replay", source["context.py"])
    memory_type = load_module("control_memory_replay", source["memory.py"]).TaskMemory
    v8_context = load_module("old_control_context_replay", source["v8/context.py"])
    v8_memory_type = load_module("old_control_memory_replay", source["v8/memory.py"]).TaskMemory
    episode = next(n for n in ast.parse(source["runtime.py"]).body if isinstance(n, ast.ClassDef) and n.name=="Episode")
    projection = next(n for n in episode.body if isinstance(n, ast.FunctionDef) and n.name=="role_state")
    role_scope = {"with_memory": context.with_memory}
    exec(compile(ast.Module([projection], []), "runtime.py:Episode.role_state", "exec"), role_scope)
    root = Path("/data/share/lizh639/sage-v8-semantic-frozen66-20261206")
    rows = []
    for out in sorted((root / "test").glob("*/attempt-*")):
        grade = json.loads((out / "grade.json").read_bytes())
        if grade["status"] != "graded" or grade.get("wz7_cleanup_verified") is not True:
            continue
        memory, old_memory, counts = memory_type(), v8_memory_type(), Counter()
        points, monitor, frame, step, last_failure = {}, {}, None, 0, None
        seen_frames = set()
        cached_frame = png = None
        max_actions = None
        raw = (out / "events.jsonl").read_bytes()
        examples = []
        for line in raw.splitlines():
            event = json.loads(line)
            kind = event["event"]
            if kind == "start":
                max_actions = event["settings"]["max_actions"]
            elif kind == "observation":
                frame = event["frame"]
                if cached_frame != frame:
                    path = out / (frame + ".png")
                    png = path.read_bytes() if path.is_file() else None
                    if png is not None:
                        assert png.startswith(b"\x89PNG\r\n\x1a\n") and sha256(png).hexdigest() == frame
                    cached_frame = frame
                if frame not in seen_frames:
                    counts["unique_observation_pngs"] += int(png is not None)
                    counts["missing_observation_pngs"] += int(png is None)
                    seen_frames.add(frame)
            elif kind == "effect":
                step += 1
                assert frame == event["frame"]
                for m in (memory, old_memory):
                    m.record_effect(step, frame, event["action"], png)
            elif kind == "memory_observation":
                assert frame == event["frame"] and step == event["step"]
                monitor = event["observation"]
                for m in (memory, old_memory):
                    m.record_monitor(step, frame, monitor, png)
            elif kind == "memory_route_rejected":
                assert frame == event["frame"] and step == event["step"]
                for m in (memory, old_memory):
                    m.record_failure(step, frame, event["reason"], event["route"], png)
                last_failure = (frame, event["route"])
            elif kind == "checkpoints":
                points = {p["item"]: {k:p[k] for k in ("item", "status", "evidence")} for p in event["items"]}
            elif kind == "request" and event["role"] in ("solver", "planner"):
                base = event["state"]
                role = event["role"]
                # v8 has already projected 'recent' and the common role fields.
                # Restore the Monitor's accepted payload at this prefix only.
                state = {k:v for k,v in base.items() if k not in {"episode_memory", "checkpoint_index"}}
                state["monitor"] = monitor
                state["checkpoints"] = list(points.values())
                assert max_actions is not None
                stub = types.SimpleNamespace(memory=memory, frame_id=frame, result=types.SimpleNamespace(actions=step),
                                             settings=types.SimpleNamespace(max_actions=max_actions))
                new = role_scope["role_state"](stub, role, state)
                original = v8_context.with_memory(role, state, old_memory, step=step, frame_id=frame)
                counts["v8_packet_reproduced"] += int(original == base)
                counts["decisions"] += 1
                counts["v8_state_utf8"] += size(base)
                counts["v9_state_utf8"] += size(new)
                for label, packet in (("v8",base),("v9",new)):
                    counts[label+"_client_state_text_utf8"] += len(json.dumps(packet, ensure_ascii=False).encode())
                counts["v9_memory_max_bytes"] = max(counts["v9_memory_max_bytes"], size(new["episode_memory"]))
                fresh = memory.latest_monitor_source == (step, frame) and bool(monitor.get("probe") or monitor.get("checkpoints"))
                counts["fresh_structured_report"] += int(fresh)
                latest = {(p["item"], p["status"]) for p in monitor.get("checkpoints", ())} if fresh else set()
                latest_pending = {(k,s) for k,s in latest if s in ("blocked","pending")}
                for version, view in [("v8",base), ("v9",new)]:
                    fields = view["checkpoint_index"]
                    packets = view["episode_memory"]["records"]
                    if last_failure:
                        counts[version+"_latest_failure_eligible"] += 1
                        counts[version+"_latest_failure_visible"] += int(any(
                            p["kind"]=="failure" and p["frame_id"] == last_failure[0]
                            and last_failure[1].startswith(p["route"].removesuffix("..."))
                            for p in packets))
                    top_points = {(label,status) for status in ("pending","blocked","done") for label in fields[status]}
                    if fresh:
                        counts[version+"_previous_labels_in_current_index"] += len(top_points-latest)
                        counts[version+"_current_labels_in_current_index"] += len(top_points & latest)
                    if latest_pending:
                        counts[version+"_eligible_latest_unresolved"] += 1
                        # The renderer can truncate long labels; inspect source step and evidence as well.
                        visible = any(p["kind"] == "checkpoint" and any(
                            p["label"].removesuffix("...") == label[:len(p["label"].removesuffix("..."))]
                            and p["status"] == status and p.get("frame_id") == frame
                            for label,status in latest_pending) for p in packets)
                        counts[version+"_latest_unresolved_with_current_frame"] += int(visible)
                    counts[version+"_historical_probes_marked"] += sum("prior_next_check" in p for p in packets)
                    ref = monitor.get("probe", {})
                    if fresh and ref:
                        counts[version+"_current_probe_opportunities"] += 1
                        counts[version+"_current_probe_visible"] += int(any(
                            p["kind"]=="probe" and p["status"]==ref["outcome"]
                            and ref["route"].startswith(p.get("route","").removesuffix("..."))
                            and ref["question"].startswith(p["label"].removesuffix("...")) for p in packets))
                targets = {"e246f6d8":45, "ce88f674":30, "bedcedc4":31}
                if event["number"] == targets.get(grade["task_id"][:8]):
                    examples.append(dict(request=event["number"],step=step,role=role,
                        probes={key:[{"step":p["step"], "question":p["label"],
                                       "advice_field":"prior_next_check" if "prior_next_check" in p
                                       else "next_check" if "next_check" in p else None}
                                     for p in value["episode_memory"]["records"] if p["kind"]=="probe"]
                                for key,value in (("v8",base),("v9",new))}))
        rows.append(dict(task=grade["task_id"], counts=dict(counts), events_sha256=sha256(raw).hexdigest(),
                         examples=examples))
    return rows


if __name__ == "__main__":
    print(json.dumps(replay(json.load(sys.stdin))))
