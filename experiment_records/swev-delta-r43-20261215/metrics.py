"""Read-only SWE-Verified audit. Run with paths to individual live directories.

Use measure(path) during solving, or summarize(rows) on one row per arm/task.
The official score, public acceptance and ability to account for usage are
independent. No implicit zeros for missing scores or unmetered requests.
"""
from collections import Counter, defaultdict
import json
from pathlib import Path

ARMS = ("delta", "r43")
USAGE = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
VERSION = ("endpoint", "peer", "requested", "returned", "version", "snapshot", "fingerprint")


def _records(path, errors):
    if not path.is_file():
        return
    with path.open("rb") as log:
        for num, line in enumerate(log, 1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
                if not isinstance(value, dict):
                    raise ValueError()
            except ValueError:
                errors.add(f"invalid_or_partial:{path.name}:{num}")
                continue
            yield value


def _versions(counter):
    return [dict(zip(VERSION, identity), count=count,
                 disclosure=("缺少服务端模型" if not identity[3] else
                             "已提供版本或快照" if identity[4] or identity[5] else "具体版本未披露"))
            for identity, count in counter.items()]


def _task(value):
    return value.split(":", 1)[1] if isinstance(value, str) and value.startswith("sweverified:") else value


def _transport(root):
    errors = set()
    worker, host = defaultdict(dict), defaultdict(dict)
    tasks = set()
    for filename, events in [("provider-events.jsonl", worker), ("host-ledger.jsonl", host)]:
        for e in _records(root / filename, errors):
            lease, kind = e.get("lease"), e.get("event")
            if not lease or not kind or kind in events[lease]:
                errors.add("missing_or_duplicate_event:" + filename)
                continue
            events[lease][kind] = e
            if events is worker:
                tasks.add((e.get("task"), e.get("arm"), e.get("experiment")))
    pinfile = root / "pair-identity.json"
    pin = next(_records(pinfile, errors), {})
    if pin:
        tasks.add((pin.get("task"), pin.get("arm"), pin.get("experiment")))
    if len(tasks) != 1:
        errors.add("missing_or_mixed_job")
    task, arm, experiment = next(iter(tasks)) if len(tasks) == 1 else (None, None, None)
    if set(worker) != set(host):
        errors.add("host_worker_lease_mismatch")
    roles, versions, usage = defaultdict(Counter), Counter(), Counter()
    n = retries = settled = 0
    for lease, ev in worker.items():
        req = ev.get("request")
        if not req:
            errors.add("missing_request")
            continue
        n += 1
        role = req.get("role") or "unknown"
        roles[role]["requests"] += 1
        retries += int(bool(req.get("retryOf")))
        model = ev.get("llm_identity", {})
        identity = (req.get("endpoint"), req.get("peer"), req.get("requested_model"),
                    model.get("returned_model"), model.get("model_version"),
                    model.get("model_snapshot"), model.get("system_fingerprint"))
        versions[identity] += 1
        bill = ev.get("settlement_accepted", {})
        u = bill.get("usage") or {}
        check = host.get(lease, {})
        if not bill:
            if "reconciliation_required" in ev:
                errors.add("reconciliation_required")
            continue
        if (not all(type(u.get(k)) is int and u[k] >= 0 for k in USAGE)
                or sum(u[k] for k in USAGE) != bill.get("tokens")
                or check.get("settled", {}).get("usage") != u
                or check.get("terminal", {}).get("usage") != u
                or check.get("terminal", {}).get("response_id") != ev.get("response", {}).get("response_id")
                or "reconciliation_required" in ev):
            errors.add("inconsistent_settlement")
            continue
        for k in USAGE:
            usage[k] += u[k]
        settled += 1
        roles[role]["tokens"] += bill["tokens"]
        roles[role]["settled"] += 1
    return dict(task=_task(task), arm=arm, experiment=experiment, source=pin.get("source"),
                roles_enabled=pin.get("roleConfig"), requests=n, retries=retries,
                settled=settled, reconciled=bool(n and settled == n and not errors),
                tokens=sum(usage.values()) if settled else None, usage=dict(usage),
                roles=dict(roles), versions=_versions(versions), ledger_issues=sorted(errors))


# Event names shared by both sources. Omit nonexistent observations instead
# of inferring that an off switch, timeout, or skipped action had an effect.
COUNTS = {
    "planner_starts": "semantic_planner_started", "plan_accepted": "semantic_plan_accepted",
    "plan_failures": "semantic_plan_failed", "replan_queued": "semantic_replan_queued",
    "route_actions": "semantic_route_action", "route_evictions": "semantic_route_evicted",
    "monitor_reviews": "monitor_review", "monitor_unavailable": "monitor_unavailable",
    "advisor_responses": "advisor_response", "completion_intents": "completion_intent",
    "critic_plans": "critic_plan_registered", "critic_verdicts": "critic_review",
    "critic_no_checks": "critic_plan_needs_followup", "critic_protocol_errors": "critic_protocol_error",
    "critic_unavailable": "critic_unavailable", "critic_unavailable_rounds": "critic_checks_unavailable",
    "critic_checker_repairs": "critic_checker_repair", "critic_reused": "critic_receipt_reused",
    "critic_counterexamples": "critic_counterexample_returned",
    "context_refreshes": "context_refreshed", "panel_updates": "pre_step_context_update",
    "history_reads": "history_read", "history_searches": "history_search",
    "evidence_reloads": "evidence_reference_loaded", "memory_interventions": "memory_intervention",
    "memory_action_bindings": "memory_action_bound", "semantic_memory_reviews": "semantic_memory_review",
    "tools_admitted": "tool_admitted", "evo_decisions": "evo_decision",
    "evo_opportunities": "evo_review_opportunity",
}


def _journal(root):
    issues, counts = set(), Counter()
    files = sorted((root / "kz").glob("*.jsonl"))
    if len(files) != 1:
        issues.add("missing_or_multiple_journals")
    switches = proposals = observations = stalls = 0
    seen, decisions, selected, executed = set(), {}, {}, set()
    check_ids, passed, available = set(), set(), set()
    requested = accepted = queued = paired = advanced = 0
    monitor_plans = monitor_switches = counter_plans = counter_switches = 0
    final = last_completion = policy = None
    sessions = set()
    for path in files:
        for e in _records(path, issues):
            tag, session = e.get("event"), e.get("session")
            if not isinstance(tag, str):
                issues.add("invalid_journal_event")
                continue
            sessions.add(session)
            if "commitSeq" in e and "eventIndex" in e:
                key = (session, e["commitSeq"], e["eventIndex"])
                if key in seen:
                    issues.add("duplicate_journal_event")
                    continue
                seen.add(key)
            counts[tag] += 1
            if tag == "delta_review_policy_loaded":
                policy = {k: e.get(k) for k in ("sourceHash", "explorationId", "monitorEnabled",
                          "semanticPlannerEnabled", "criticEnabled", "explorationPolicy")}
            elif tag in ("semantic_route_selected", "semantic_route_switched"):
                change = bool(e.get("from") and e.get("to") and e["from"] != e["to"])
                switches += int(change)
                proposals += len(e.get("proposed_ids") or [])
                trigger = e.get("trigger") or {}
                if trigger.get("kind") == "monitor_stalled":
                    monitor_plans += 1
                    monitor_switches += int(change)
                if trigger.get("counterexample"):
                    counter_plans += 1
                    counter_switches += int(change)
            elif tag == "semantic_route_observation" and e.get("complete"):
                observations += 1
                revision = (session, e.get("revision"))
                proposal = selected.get(revision)
                if (proposal and e.get("executed") and proposal.get("selected") == e.get("route_id")):
                    executed.add(revision)
            elif tag == "monitor_review":
                stalls += int(e["review"].get("verdict") == "stalled")
            elif tag == "critic_plan_registered":
                requested += len(e["plan"].get("checks") or [])
            elif tag == "critic_counterexample_returned":
                queued += int(bool(e.get("queued")))
            elif tag == "critic_contrast_result":
                paired += int(bool(e.get("paired")))
            elif tag == "outcome" and str(e.get("callId", "")).startswith("kz-critic-check-"):
                evidence = e.get("evidence") or {}
                if evidence.get("executed") and evidence.get("id"):
                    check_ids.add((session, evidence["id"]))
            elif tag in ("critic_review", "critic_check_result"):
                # Frozen Delta logs receipts inside verdicts. R4.3 also emits
                # check events. One physical execution can appear in both.
                if tag == "critic_review":
                    final = e.get("accepted")
                    accepted += int(final is True)
                    receipts = e.get("receipts") or []
                else:
                    receipts = [e]
                for r in receipts:
                    eid = r.get("evidence_id") or r.get("evidence")
                    if not eid or r.get("reused_current_receipt") or r.get("reused"):
                        continue
                    if not (r.get("executed") or r.get("executed_in_review")
                            or r.get("command_execution") in ("succeeded", "failed")):
                        continue
                    key = (session, eid)
                    check_ids.add(key)
                    if r.get("available", r.get("check_available")):
                        available.add(key)
                        if r.get("passed"):
                            passed.add(key)
            elif tag.startswith("completion_"):
                last_completion = tag
            elif tag == "evo_review_opportunity":
                advanced += int(e.get("advanced") is True)
            elif tag == "evo_decision":
                decisions[session, e["decisionId"]] = e
            elif tag == "evo_selection" and e.get("adopted"):
                prior = decisions.get((session, e["decisionId"]))
                if (prior and prior["action"] == e.get("action") != "native"
                        and prior["revision"] + 1 == e.get("revision")):
                    selected[session, e["revision"]] = e
                else:
                    issues.add("invalid_evo_selection")
    if len(sessions) > 1:
        issues.add("mixed_sessions")
    observed = {k: counts[tag] for k, tag in COUNTS.items()}
    observed.update(route_choices=counts["semantic_route_selected"] + counts["semantic_route_switched"],
                    route_candidates=proposals, route_switches=switches, route_complete=observations,
                    monitor_stalls=stalls, monitor_route_choices=monitor_plans, monitor_switches=monitor_switches,
                    critic_checks_planned=requested, critic_checks_executed=len(check_ids),
                    critic_checks_available=len(available), critic_checks_passed=len(passed),
                    critic_accepts=accepted, critic_pairs_passed=paired, critic_counterexamples_queued=queued,
                    counterexample_route_choices=counter_plans, counterexample_switches=counter_switches,
                    evo_advanced=advanced, evo_interventions=sum(d["action"] != "native" for d in decisions.values()),
                    evo_adopted=len(selected), evo_executed=len(executed))
    return dict(mechanisms=observed, last_critic_accepted=final, last_completion=last_completion,
                policy=policy, journal_issues=sorted(issues))


def measure(path):
    """One live directory. During execution tokens are a reconciled lower bound."""
    root = Path(path)
    row = _transport(root)
    row.update(_journal(root))
    official = root / "official.json"
    row["score"] = None
    if official.is_file():
        try:
            result = json.loads(official.read_bytes())
            if row["task"] is not None and _task(result.get("id")) != row["task"]:
                raise ValueError("official task mismatch")
            score = result["score"]
            if type(score) not in (int, float) or score not in (0, 1):
                raise ValueError("invalid official score")
            row.update(task=_task(result["id"]), score=int(score))
        except (ValueError, KeyError) as exc:
            row["score_error"] = str(exc)
    return row


def _summary(rows):
    scored = [r for r in rows if r["score"] in (0, 1)]
    metered = [r for r in scored if r["reconciled"] and r["tokens"] is not None]
    logs = [r for r in scored if not r["journal_issues"]]
    accepted = [r for r in logs if r["last_critic_accepted"] is True]
    totals, versions, roles = Counter(), Counter(), defaultdict(Counter)
    for r in logs:
        totals.update(r["mechanisms"])
    for r in rows:
        for identity in r["versions"]:
            versions[tuple(identity[k] for k in VERSION)] += identity["count"]
    for r in metered:
        for name, role in r["roles"].items():
            roles[name].update(role)
    passed = sum(r["score"] for r in scored)
    return dict(attempts=len(rows), scored=len(scored), passed=passed,
                success_rate=passed / len(scored) if scored else None,
                tokens=sum(r["tokens"] for r in metered) if metered and len(scored) == len(metered) else None,
                metered_scores=len(metered), roles=dict(roles),
                requests=sum(r["requests"] for r in rows), settled=sum(r["settled"] for r in rows),
                known_tokens_all_attempts=sum(r["tokens"] or 0 for r in rows),
                versions=_versions(versions), scored_journals=len(logs), mechanisms=dict(totals),
                last_critic_accepted=len(accepted), accepted_official_zero=sum(not r["score"] for r in accepted),
                no_critic_verdict=sum(r["last_critic_accepted"] is None for r in logs))


def summarize(rows):
    """Input must be unique by arm/task. Never pick the highest-scoring retry."""
    by_task = defaultdict(dict)
    for row in rows:
        task, arm = row["task"], row["arm"]
        if arm not in ARMS or not task:
            raise ValueError("Missing or invalid task/arm; assign the scheduler's labels for unstarted jobs")
        if arm in by_task[task]:
            raise ValueError("Duplicate arm/task: resolve attempts using the dispatch ledger")
        by_task[task][arm] = row

    def groups(keys):
        return {arm: _summary([by_task[t][arm] for t in keys if arm in by_task[t]]) for arm in ARMS}

    paired = sorted(t for t, both in by_task.items()
                    if all(a in both and both[a]["score"] in (0, 1) for a in ARMS))
    joint = [t for t in paired if all(by_task[t][a]["score"] == 1 for a in ARMS)]
    return dict(arms=groups(by_task), paired=groups(paired), joint=groups(joint),
                paired_tasks=paired, joint_tasks=joint)


if __name__ == "__main__":
    import sys
    rows = [measure(p) for p in sys.argv[1:]]
    data = {"rows": rows}
    if all(r["task"] and r["arm"] in ARMS for r in rows):
        data.update(summarize(rows))
    print(json.dumps(data, ensure_ascii=False, indent=2))
