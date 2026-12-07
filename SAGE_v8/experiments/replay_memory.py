"""Measure v4/v8 decision-state projections over the same chronological v4 events."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys

VERSION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(VERSION / "src"))
from sage8.context import with_memory
from sage8.core import object_reply
from sage8.memory import TaskMemory

DEFAULT_ARCHIVE = VERSION.parent / "SAGE_v6/runs/audit-repair-20261126/evidence.json"
MIN_AGE = 9  # One action beyond the original eight-action recent history.
REPEAT_REASON = "Repeated control blocked on a recurring screen. Select a different route."
SAVE_CASE = "e246f6d8-78d7-44ac-b668-fcf47946cb50"


def packed(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def measure(counts, name, target, old, new):
    counts[name + ".eligible"] += len(target)
    counts[name + ".v4"] += len(target & old)
    counts[name + ".v8"] += len(target & new)
    counts[name + ".both"] += len(target & old & new)


def visible(state, frames):
    """Read only the structured fields exposed to the role; no semantic label matching."""
    points = state.get("checkpoints", []) + state.get("monitor", {}).get("checkpoints", [])
    items = {(p["item"], p["status"]) for p in points}
    index = state.get("checkpoint_index", {})
    for status in ("done", "pending", "blocked"):
        items.update((label, status) for label in index.get(status, []))
    anchors = {(p["item"], p["status"], p["frame"]) for p in points if p.get("frame")}
    failures = {row["frame"] for row in state.get("failed_routes", [])}
    for row in state.get("episode_memory", {}).get("records", []):
        if row["kind"] == "checkpoint":
            items.add((row["label"], row["status"]))
            anchors.add((row["label"], row["status"], row["frame_id"]))
        elif row["kind"] == "failure":
            failures.add(row["frame_id"])
    # A hash mentioned in text is a reference. It does not prove pixel inspection.
    encoded = packed(state)
    return items, anchors, failures, encoded, set(frames)


def compare(counts, state, projected, frames, checkpoints, failures, step):
    refs = {(p["item"], p["status"], p["frame"]) for p in checkpoints.values()
            if step - p["action"] >= MIN_AGE}
    ref_items = {(label, status) for label, status, _ in refs}
    ref_frames = {frame for _, _, frame in refs}
    old_items, old_anchors, old_failures, old_text, old_images = visible(state, frames)
    new_items, new_anchors, new_failures, new_text, new_images = visible(projected, frames)
    counts["decisions"] += 1
    counts["decisions_with_old_checkpoint"] += bool(refs)
    counts["state_utf8_bytes.v4"] += len(old_text.encode())
    counts["state_utf8_bytes.v8"] += len(new_text.encode())
    measure(counts, "old_checkpoint", ref_items, old_items, new_items)
    measure(counts, "old_checkpoint_bound_to_frame", refs, old_anchors, new_anchors)
    measure(counts, "old_frame_id_visible", ref_frames,
            {f for f in ref_frames if f in old_text or f in old_images},
            {f for f in ref_frames if f in new_text or f in new_images})
    measure(counts, "failure_frame_in_route_memory", set(failures), old_failures, new_failures)
    measure(counts, "old_failure_frame_in_route_memory",
            {f for f, at in failures.items() if step - at >= MIN_AGE}, old_failures, new_failures)


def totals(groups):
    combined = Counter()
    for group in groups:
        combined.update(group)
    return combined


def replay_episode(task_id, events):
    roles, inputs = defaultdict(Counter), Counter()
    memory = TaskMemory()
    checkpoints, failures = {}, {}
    frame = None
    observed_frames = set()
    step = 0
    monitor = repaired = None
    review = None
    saves, inspected = [], []
    for event in events:
        kind = event["event"]
        if kind == "observation":
            frame = event["frame"]
            observed_frames.add(frame)
        elif kind == "effect":
            step += 1
            if event["frame"] != frame:
                raise ValueError("Effect is not attached to its post-action observation")
            memory.record_effect(step, event["frame"], event["action"])
            inputs["confirmed_gui_actions"] += 1
            if task_id == SAVE_CASE and event["action"] == {"kind": "hotkey", "args": {"keys": ["ctrl", "s"]}}:
                saves.append({"step": step, "frame_id": event["frame"]})
        elif kind == "reply" and event["role"] in {"monitor", "repair"}:
            try:
                reply = object_reply(event["text"])
            except ValueError:
                reply = None
            if event["role"] == "monitor":
                monitor = reply
            else:
                repaired = reply
        elif kind == "repair_role_accepted" and event["role"] == "monitor":
            monitor = repaired
        elif kind == "role_reply_normalized" and event["role"] == "monitor":
            monitor = event["normalized"]
        elif kind == "checkpoints":
            # This event is emitted only after v4 has validated the Monitor response.
            # The source snapshot is cumulative. Feed v8 only this action's entries.
            checkpoints = {p["item"]: p for p in event["items"]}
            if any(p["action"] > step or p["frame"] not in observed_frames for p in checkpoints.values()):
                raise ValueError("Snapshot contains a checkpoint outside the visible prefix")
            points = [{k: p[k] for k in ("item", "status", "evidence")}
                      for p in checkpoints.values() if p["action"] == step and p["frame"] == frame]
            if not points:
                raise ValueError("Accepted checkpoint snapshot does not match its observation")
            additions = {"checkpoints": points}
            accepted = {p["item"]: p for p in points}
            source = monitor.get("checkpoints", []) if monitor else []
            if source and {p["item"]: {k: p.get(k) for k in ("item", "status", "evidence")}
                           for p in source} == accepted:
                # The snapshot preserves checkpoint-map order. Match the accepted
                # Monitor reply order to recover tie-breaking in the online index.
                additions["checkpoints"] = [accepted[p["item"]] for p in source]
                additions.update({k: monitor[k] for k in ("progress", "replan", "evidence") if k in monitor})
            else:
                # A repaired response or a different snapshot order can obscure the
                # original summary; checkpoint text/ownership still come from v4.
                inputs["monitor_summaries_unavailable"] += 1
            memory.record_monitor(step, frame, additions)
            inputs["accepted_monitor_snapshots"] += 1
        elif kind in {"repeat_blocked", "completion_rejected"}:
            if kind == "repeat_blocked":
                if event["frame"] != frame:
                    raise ValueError("Blocked action has a different observation")
                route = json.dumps(event["action"], ensure_ascii=False, sort_keys=True)
                reason = REPEAT_REASON
            else:
                if review is None:
                    raise ValueError("Rejected completion has no preceding Critic review")
                route = review["mode"] + ": " + review["untrusted_claim"]
                reason = event["evidence"]
            memory.record_failure(step, frame, reason, route)
            failures[frame] = step
            inputs[kind] += 1
        elif kind == "request":
            role, state = event["role"], event["state"]
            if role == "critic" and state.get("phase") == "review":
                review = state
            elif role not in {"solver", "planner", "monitor"}:
                continue
            projected = with_memory(role, state, memory, step=step, frame_id=frame)
            compare(roles[role], state, projected, event["frames"], checkpoints, failures, step)
            if task_id == SAVE_CASE and role == "critic" and event["number"] in (39, 64):
                inspected.append({"request": event["number"], "step": step, "save_events_so_far": saves.copy(),
                                  "v4_recent_save_frames": [r["frame"] for r in state.get("recent", []) if
                                      r["action"] == {"kind": "hotkey", "args": {"keys": ["ctrl", "s"]}}],
                                  "v4_available_save_frames": [s["frame_id"] for s in saves
                                                               if s["frame_id"] in state["available_frames"]],
                                  "v8_extra_fields": {k: v for k, v in projected.items() if k not in state}})
    return roles, inputs, inspected


def run(path):
    raw = path.read_bytes()
    archive = json.loads(raw.decode("utf-8-sig"))
    roles, inputs, per_task = defaultdict(Counter), Counter(), {}
    save_case = []
    for row in archive["regressions"]:
        task_id = row["task"]
        if task_id in per_task:
            raise ValueError("Duplicate historical task")
        counts, sources, inspected = replay_episode(task_id, row["v4"]["events"])
        save_case.extend(inspected)
        for role, values in counts.items():
            roles[role].update(values)
        inputs.update(sources)
        per_task[task_id] = totals(counts.values())
    total = totals(roles.values())
    sources = [Path(__file__), VERSION / "src/sage8/memory.py", VERSION / "src/sage8/context.py"]
    return dict(archive_sha256=sha256(raw).hexdigest(), episodes=len(per_task),
                implementation_sha256={p.name: sha256(p.read_bytes()).hexdigest() for p in sources},
                scope="Historical regression cases selected in a prior audit; v4 event prefixes only.",
                minimum_age_in_completed_actions=MIN_AGE, input_events=inputs,
                totals=total, by_role=roles, by_task=per_task, save_hotkey_case=save_case,
                interpretation=[
                    "Each eligible unit is counted at each decision where present. Roles and tasks contribute unequal numbers of decisions.",
                    "Old checkpoints are the latest accepted record for each exact item whose source is at least nine actions old. "
                    "Matching uses the structured item and status; text paraphrases are not matched. Bound-to-frame also requires the source hash on that record.",
                    "Frame-ID visibility also searches all text and the original request's image hashes. The audit contains no image bytes. "
                    "The v8 projection receives no archived pixels and uses the recorded v4 Critic frame choices.",
                    "Failure coverage counts distinct failure frames in structured route memory. A historical narrative can describe a failure without this marker.",
                    "State bytes use compact UTF-8 JSON; prompts, pixels and model tokens are excluded. "
                    "Requests, actions and Monitor outputs remain the observed v4 sequence; this is not a v8 benchmark score.",
                ])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = json.dumps(run(args.archive), indent=2, ensure_ascii=False, sort_keys=True)
    if args.out:
        args.out.write_text(report + "\n", encoding="utf-8")
    else:
        print(report)
