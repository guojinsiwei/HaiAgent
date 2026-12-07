"""Read-only extraction of paired official v4/v8 native traces on WZ7.

The manifest arrives through stdin. The output omits goals, screenshots, model
text, typed values and complete action arguments.
"""
import hashlib
import json
from collections import Counter
from pathlib import Path
import sys


def sha(data):
    return hashlib.sha256(data).hexdigest()


def frame_alias(frame, labels):
    if frame not in labels:
        labels[frame] = len(labels) + 1
    return labels[frame]


def extract(path, expected):
    grade_data = path.read_bytes()
    assert sha(grade_data) == expected
    grade = json.loads(grade_data)
    result = json.loads(path.with_name("result.json").read_text())
    raw = path.with_name("events.jsonl").read_bytes()
    rows = [json.loads(line) for line in raw.splitlines()]
    stats, reasons, roles, field_counts = Counter(), Counter(), Counter(), Counter()
    prior_actions, frames, aliases = {}, {}, {}
    step, current, inspections, state_bytes = 0, None, 0, 0
    probes = Counter()
    question_ids, route_ids, probe_rows, invalid_shapes = {}, {}, [], []
    effects, repeated, problems, solver_memory = [], [], [], []
    for row in rows:
        event = row["event"]
        stats[event] += 1
        if event == "request":
            role, state = row["role"], row["state"]
            roles[role] += 1
            state_bytes += len(json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode())
            if role == "critic" and state.get("phase") == "review" and len(row["frames"]) > 1:
                inspections += 1
            if role == "solver":
                packet = state.get("episode_memory", {})
                records = packet.get("records", [])
                kinds = Counter(r["kind"] for r in records)
                field_counts.update(kinds)
                solver_memory.append([step, kinds.get("probe", 0), kinds.get("failure", 0),
                                      len(state.get("recent", []))])
        if event == "memory_observation":
            value = row["observation"]
            probe = value.get("probe")
            if isinstance(probe, dict):
                probes[probe["outcome"]] += 1
                question = probe["question"].strip()[:600]
                route = probe["route"].strip()[:600]
                probe_rows.append([step, question_ids.setdefault(question, len(question_ids) + 1),
                                    route_ids.setdefault(route, len(route_ids) + 1), probe["outcome"]])
        if event == "dispatch":
            action = row["action"]
            key = json.dumps(action, sort_keys=True)
            if key not in aliases:
                aliases[key] = len(aliases) + 1
            current = (action["kind"], aliases[key], frame_alias(row["frame"], frames))
        if event == "effect":
            step += 1
            kind, key, before = current
            after = frame_alias(row["frame"], frames)
            effects.append([kind, key, before, after, row.get("stalled")])
            combined = (key, before)
            if combined in prior_actions:
                repeated.append([step, prior_actions[combined], kind, before, before == after])
            prior_actions[combined] = step
        if event in {"repeat_blocked", "recovery_edge", "completion_rejected", "invalid_action", "invalid_role_reply"}:
            why = row.get("reason") or ""
            # Avoid logging model-controlled exception strings with task values.
            why = why.split(":", 1)[0].split("\n", 1)[0][:90] if why else ""
            reasons[(event, row.get("role", ""), why)] += 1
            problems.append([step, event, row.get("role", ""), why])
        if event == "invalid_action" and row.get("text"):
            import re
            blocks = re.findall(r"```\w*\s*\n(.*?)```",row["text"],re.S)
            shapes = [re.findall(r"(?:computer|pyautogui)\.[A-Za-z_]+", content) for content in blocks]
            invalid_shapes.append(dict(step=step, reason=why, calls_by_block=shapes))
    return dict(events_sha256=sha(raw), grade_sha256=sha(grade_data), score=grade["score"],
                episode_status=grade["episode_status"], stats=stats, role_calls=roles,
                exact_action_and_before_frame_recurrences=repeated, action_effects=effects,
                problems=problems, solver_packet_record_counts=field_counts,
                solver_memory_rows=solver_memory, probe_outcomes=probes, probe_rows=probe_rows,
                invalid_action_shapes=invalid_shapes, critic_inspections=inspections,
                state_bytes=state_bytes, result_status=result.get("status"))


def main():
    cases = []
    for row in json.load(sys.stdin):
        pair = {key: extract(Path(row[key + "_path"]), row[key + "_sha256"]) for key in ("v4", "v8")}
        cases.append(dict(task_id=row["task_id"], **pair))
    print(json.dumps(cases, separators=(",", ":")))


if __name__ == "__main__":
    main()
