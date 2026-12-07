"""Independent, read-only checks of v9 memory coverage on archived v8 decisions.

Run from the repository with a WZ7 connection. The original projection is reused
verbatim; the hook observes its already-constructed v8/v9 packets and original
Monitor report. No worker, model client or GUI environment is constructed.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import inspect
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
AUDIT = HERE.parent
ROOT = AUDIT.parents[1]
sys.path[:0] = [str(ROOT / "SAGE_v6/experiments"), str(AUDIT.parent / "src")]
from sage9.context import with_memory
from sage9.memory import TaskMemory
from sage9.roles import valid_probe
from server_command import run


def count_detail(counts, examples, memory, event, step, frame, fresh, monitor, base, new):
    role = event["role"]
    targets = {(p["item"], p["status"]) for p in monitor.get("checkpoints", ())
               if p["status"] in ("blocked", "pending")} if fresh else set()
    counts["all_decisions"] += 1
    counts["distinct_pending_item_opportunities"] += len(targets)
    counts["eligible_for_all"] += bool(targets)
    for key, state in (("v8", base), ("v9", new)):
        records = state["episode_memory"]["records"]
        present = {(label, status) for label, status in targets if any(
            r["kind"] == "checkpoint" and r["status"] == status and r["frame_id"] == frame
            and label.startswith(r["label"].removesuffix("...")) for r in records)}
        counts[key + "_item_correct_current_source"] += len(present)
        counts[key + "_decisions_with_any"] += bool(present)
        counts[key + "_decisions_with_every"] += bool(targets and present == targets)
        if key == "v9" and targets and not present:
            repeated = []
            for label, status in sorted(targets):
                entry = memory._entries["checkpoint"].get((label, ""))
                repeated.append(bool(entry and entry.last_seen == step and entry.fact.frame_id != frame))
            examples.append({"request": event["number"], "step": step, "role": role, "pending": len(targets),
                             "all_pending_kept_earlier_source": all(repeated)})
    latest_is_here = memory.latest_monitor_source == (step, frame)
    if not fresh:
        counts["without_fresh_structured_report"] += 1
        counts["with_current_observation_only"] += latest_is_here
        stale_next = any(r["kind"] == "probe" and r.get("next_check") and r["step"] < step
                         for r in new["episode_memory"]["records"])
        counts["without_fresh_structure_exposing_old_next_check"] += stale_next
        counts["with_current_observation_only_exposing_old_next_check"] += latest_is_here and stale_next


def monitor_candidates(event, counts, context, memory, old_context, old_memory, points, step, frame):
    base = event["state"]
    state = {k:v for k,v in base.items() if k not in {"episode_memory", "checkpoint_index"}}
    state["checkpoints"] = list(points.values())
    projected = old_context.with_memory("monitor", state, old_memory, step=step, frame_id=frame)
    assert projected == base, ("monitor packet not reproduced", event["number"])
    counts["monitor_requests_reproduced"] += 1
    net = context.with_memory("monitor", state, memory, step=step, frame_id=frame)
    shown = {p["route_ref"] for p in net["episode_memory"]["records"] if p["kind"] == "probe"}
    available = {(p.label,p.route): p.route_ref for p in memory._entries["probe"].values()}
    counts["monitor_with_any_prior_route_stored"] += bool(available)
    counts["monitor_with_any_prior_route_shown"] += bool(shown)
    open_refs = {p.route_ref for p in memory._entries["probe"].values() if p.fact.status == "open"}
    return available, shown, open_refs


def check_probe(available, shown, open_refs, observed, counts, examples, step):
    if "probe" not in observed:
        return
    p = observed["probe"]
    counts["archived_probes"] += 1
    counts["probe_with_any_open_stored"] += bool(open_refs)
    counts["probe_with_any_open_shown"] += bool(open_refs & shown)
    exact_question = {ref for (question,_),ref in available.items() if question==p["question"]}
    if exact_question:
        counts["probe_matching_prior_question"] += 1
        counts["probe_matching_prior_question_with_ref_shown"] += bool(exact_question & shown)
        examples.append(dict(probe_update_opportunity_at_step=step,
                             same_question_reference_shown=bool(exact_question & shown),
                             exact_question_and_route=(p["question"],p["route"]) in available))


def exercise_contract():
    digest = lambda value: sha256(str(value).encode()).hexdigest()
    m = TaskMemory()
    def probe(question, route, outcome="open"):
        return dict(question=question, route=route, observation="visible result", outcome=outcome,
                    next_check="inspect field" if outcome == "open" else "")
    a = probe("Which format?", "inspect title")
    b = probe("Which size?", "inspect properties")
    m.record_monitor(1, digest(1), {"probe": a})
    m.record_monitor(2, digest(2), {"probe": b})
    packet = with_memory("monitor", {}, m, step=3, frame_id=digest(3))
    refs = {r["route"]: r["route_ref"] for r in packet["episode_memory"]["records"]}
    correct_rewording = {**probe("Which dimensions?", "properties panel", "supported"),
                         "continues": refs[b["route"]]}
    wrong_but_shown = {**b, "outcome": "supported", "continues": refs[a["route"]]}
    assert valid_probe(correct_rewording) and valid_probe(wrong_but_shown)
    right = m.bind_probe(correct_rewording, packet)
    wrong = m.bind_probe(wrong_but_shown, packet)
    assert right["route"] == b["route"]
    assert m.bind_probe({**wrong_but_shown, "continues": "p-" + "0"*16}, packet) is None
    assert wrong["question"] == a["question"] and wrong["route"] == a["route"]
    m.record_monitor(3, digest(3), {"probe": wrong})
    rows = with_memory("monitor", {}, m, step=3, frame_id=digest(3))["episode_memory"]["records"]
    outcome = {r["route"]: r["status"] for r in rows if r["kind"] == "probe"}
    assert outcome == {a["route"]: "supported", b["route"]: "open"}
    m.record_effect(4, digest(4), {"kind": "hotkey", "args": {"keys": ["ctrl", "s"]}})
    m.record_effect(5, digest(5), {"kind": "middle_click", "args": {"x": 12, "y": 33}})
    [receipt] = m.observed_actions(step=5)
    assert "later_gui_step" not in receipt
    return {"correct_reworded_reference_updates_intended_route": True, "unshown_reference_rejected": True,
            "another_shown_reference_overrides_conflicting_route_text": outcome,
            "save_followed_by_middle_click_has_later_gui_step_in_shortcut_receipt": False}


def main():
    source = {n: (AUDIT.parent/"src/sage9"/n).read_text(encoding="utf-8")
              for n in ("context.py", "memory.py", "runtime.py")}
    for n in ("context.py", "memory.py"):
        source["v8/"+n] = (ROOT/"SAGE_v8/src/sage8"/n).read_text(encoding="utf-8")
    replay = AUDIT/"context_replay_remote.py"
    known = json.loads((AUDIT/"context_replay.json").read_bytes())
    assert sha256(replay.read_bytes()).hexdigest() == known["hash_sources"][replay.name]
    assert all(sha256(s.encode()).hexdigest() == known["hash_sources"][n] for n,s in source.items())
    code = replay.read_text(encoding="utf-8")
    anchor = '                targets = {"e246f6d8"'
    assert code.count(anchor) == 1
    call = "                count_detail(counts, examples, memory, event, step, frame, fresh, monitor, base, new)\n"
    code = "\n".join(inspect.getsource(f) for f in (count_detail, monitor_candidates,check_probe)) + "\n" + code.replace(anchor, call + anchor)
    anchor = '            elif kind == "memory_observation":'
    assert code.count(anchor) == 1
    code = code.replace(anchor, '''            elif kind == "request" and event["role"] == "monitor":
                available, shown, open_refs = monitor_candidates(event, counts, context, memory, v8_context, old_memory,
                                                      points, step, frame)
''' + anchor + '''
                check_probe(available, shown, open_refs, event["observation"], counts, examples, step)''')
    rows = json.loads(run(code, json.dumps(source), timeout=180))
    paired = json.loads((AUDIT/"paired-trajectory-audit.json").read_bytes())["rows"]
    groups = {r["task_id"]:r["pair"] for r in paired}
    earlier = {r["task"]:r for r in known["rows"]}
    assert len(rows) == len(earlier) == len(groups) == 66
    totals, misses, opportunities = defaultdict(Counter), [], []
    keys = ("all_decisions", "distinct_pending_item_opportunities", "eligible_for_all",
            "v8_item_correct_current_source", "v9_item_correct_current_source",
            "v8_decisions_with_any", "v9_decisions_with_any", "v8_decisions_with_every", "v9_decisions_with_every",
            "without_fresh_structured_report", "with_current_observation_only",
            "without_fresh_structure_exposing_old_next_check", "with_current_observation_only_exposing_old_next_check",
            "monitor_requests_reproduced", "monitor_with_any_prior_route_stored", "monitor_with_any_prior_route_shown",
            "archived_probes", "probe_matching_prior_question", "probe_matching_prior_question_with_ref_shown",
            "probe_with_any_open_stored", "probe_with_any_open_shown")
    for row in rows:
        tid, c = row["task"], row["counts"]
        assert row["events_sha256"] == earlier[tid]["events_sha256"]
        assert all(c.get(k,0)==v for k,v in earlier[tid]["counts"].items())
        for group in ("all", groups[tid]):
            totals[group].update({k:c.get(k,0) for k in keys})
        for e in row["examples"]:
            if "pending" in e:
                misses.append(dict(task=tid, **e))
            if "probe_update_opportunity_at_step" in e:
                opportunities.append(dict(task=tid, **e))
    per_task_groups = {}
    for eligible, actual in (("v9_eligible_latest_unresolved", "v9_latest_unresolved_with_current_frame"),
                            ("v9_latest_failure_eligible", "v9_latest_failure_visible")):
        per_task_groups[actual] = {r["task"]:r["counts"].get(eligible,0)-r["counts"].get(actual,0)
            for r in rows if r["counts"].get(eligible,0)>r["counts"].get(actual,0)}
    report = {"scope":"Same 66 v8 frozen attempts and original model replies. Decisions repeat across steps. "
                     "The all-items check counts distinct pending or blocked labels/statuses in a single Monitor "
                     "report and checks source-frame identity with the same displayed-label rule as the original "
                     "replay. A returned older next_check can still be relevant. Synthetic contract examples "
                     "test possible behavior only.", "source_sha256":known["hash_sources"], "groups":totals,
              "tasks_with_residuals":per_task_groups,"no_unresolved_item_on_current_frame":misses,
              "repeated_probe_questions":opportunities,
              "synthetic_contract_checks":exercise_contract()}
    (HERE/"memory-results.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(totals["all"]))


if __name__ == "__main__":
    main()
