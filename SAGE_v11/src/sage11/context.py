"""Select task-local history for the next decision from the state available at that instant."""
import json


def checkpoint_index(points, current_labels=None):
    """Keep a small directory even for items whose full evidence was not retrieved."""
    index = {"pending": [], "blocked": [], "done": [], "omitted": len(points)}
    # Show unresolved items first and use the original labels; a shortened label can
    # merge two distinct filenames. Record omissions if the directory itself fills.
    groups = [(index, points)]
    if current_labels is not None:
        # Missing from this report does not establish completion. Keep the
        # last-known status without mixing historical labels into this turn's list.
        earlier = {"pending": [], "blocked": [], "done": []}
        index["earlier_reports"] = earlier
        groups = [(index, [p for p in points if p["item"] in current_labels]),
                  (earlier, [p for p in reversed(points) if p["item"] not in current_labels])]
    for group, items in groups:
        for status in ("pending", "blocked", "done"):
            for point in items:
                if point["status"] != status:
                    continue
                group[status].append(point["item"])
                index["omitted"] -= 1
                if len(json.dumps(index, ensure_ascii=True)) > 2048:
                    group[status].pop()
                    index["omitted"] += 1
    return index


def recall_query(role, state):
    """Keep current evidence and outstanding requirements ahead of generic task text."""
    if role == "critic":
        focus = json.dumps(state.get("criteria", []), ensure_ascii=False)[:1800]
    else:
        observation = state.get("monitor") or {}
        probe = observation.get("probe", {})
        focus = " ".join((probe.get("question", "")[:220], probe.get("next_check", "")[:220],
                          state.get("feedback", "")[:350], observation.get("evidence", "")[:400],
                          state.get("plan", "")[:550]))
    return (focus + " " + state.get("original_task", "")[:1200]).strip()


def with_memory(role, state, memory, *, step, frame_id):
    if role not in {"planner", "solver", "monitor", "critic"} or (
            role == "critic" and state.get("phase") != "review"):
        return state
    result = dict(state)
    source = memory.latest_monitor_source
    decision = role in {"solver", "planner"}
    monitor = state.get("monitor") or {}
    if decision and monitor and source != (step, frame_id):
        # A queue or a fresh screenshot after Critic can advance the GUI before
        # Monitor runs again. Keep the last observation with its real provenance.
        if source is not None and source[0] <= step:
            result["previous_monitor"] = {"step": source[0], "frame_id": source[1],
                                          "evidence": monitor.get("evidence", "")}
        monitor = {}
        result["monitor"] = {}
    current_report = (decision and source == (step, frame_id)
                      and bool(monitor.get("probe") or monitor.get("checkpoints")))
    packet = memory.context(role, recall_query(role, result), step=step, frame_id=frame_id,
                            current_report=current_report, reported_points=monitor.get("checkpoints", ()))
    if role == "critic":
        # The index identifies images to inspect. Prior opinions and route advice
        # are not shown as evidence to the independent reviewer.
        retained = set(state["available_frames"])
        result["evidence_index"] = []
        result["observed_actions"] = memory.observed_actions(step=step)
        seen = set()
        for row in packet["records"]:
            # Derive any descriptive target from the independent criteria. Never
            # pass Monitor's prose (which can itself assert success) as an image label.
            cue = (row["label"] + " " + row["observation"]).casefold()
            targets = [c["target"] for c in state["criteria"] if c["target"].casefold() in cue]
            for source in (row, row.get("previous"), row.get("first_source")):
                if not source or source["frame_id"] not in retained or source["frame_id"] in seen:
                    continue
                seen.add(source["frame_id"])
                entry = {"source": row["kind"], "step": source["step"], "frame_id": source["frame_id"]}
                if targets:
                    entry["target"] = targets[0][:100]
                result["evidence_index"].append(entry)
        return result
    labels = {p["item"] for p in monitor.get("checkpoints", ())} if decision and source is not None else None
    result["checkpoint_index"] = checkpoint_index(result.pop("checkpoints", []), current_labels=labels)
    result.pop("failed_routes", None)
    if "recent" in result:
        result["recent"] = result["recent"][-4:]
    if "monitor" in result:
        result["monitor"] = {k: v for k, v in result["monitor"].items()
                             if k in {"progress", "replan", "evidence"}}
    # One free-form recollection suffices alongside the structured routes and
    # checkpoints. The current Monitor observation already appears in its own field.
    selected = []
    has_observation = False
    for row in packet["records"]:
        if row["kind"] == "observation":
            if has_observation or (row["step"] == step and result.get("monitor", {}).get("evidence")):
                continue
            has_observation = True
            row = {**row, "label": "Monitor"}
        selected.append(row)
    packet = {**packet, "records": selected}
    result["episode_memory"] = packet
    return result
