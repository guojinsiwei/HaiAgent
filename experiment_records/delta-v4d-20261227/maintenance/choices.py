"""Read-only v4D route audit. Run at the experiment root with python3 -B -.

One row per started attempt. Only score != null is graded. first_proposed
counts the first Planner reply, proposed the first accepted plan (including
omitted duplicates). high_score applies the score gate before step dedup;
shortlist comes directly from the recorded draw. No model text is exported.
"""
import hashlib
import json
import re
from collections import Counter
from pathlib import Path


ROOT = Path("/EXAMPLE_WORKSPACE/motivation-classics-20261220")
PLANS = {
    "swe0": "a72c746a966944e73ce148e79603fca0299805dd5ef360123fc55978ada4991f",
    "swe1": "72b07d3383de0be08156baa92ff3f96e368d2d3db00bb93a4de262c5447a6b37",
    "tba": "898e67715397e13bd2050e8f0560853cdb82d9a50037b732207de4cd9214dce1",
}
SOURCE = "7a6bb7b30210f976fd4a775a1048133594f95551e1b1bfd68de3163fd636afa8"
EVENT = re.compile(br'"event"\s*:\s*"([a-z_]+)"')


def read(path):
    return json.loads(path.read_bytes())


def route_id(value):
    return value if isinstance(value, str) and re.fullmatch(r"D[1-9][0-9]*", value) else None


def proposals(output):
    # Same JSON/fenced-JSON envelope as roles.mjs. Never emit broken JSON.
    try:
        start = output.index("{")
        response, end = json.JSONDecoder().raw_decode(output, start)
        routes = response.get("new_routes")
        if isinstance(routes, list) and not re.search(r"[{}]", output[end:]):
            return routes
    except (AttributeError, ValueError, TypeError, RecursionError):
        pass
    return None


def key(text):
    return re.sub(r"[^\w./]+", " ", text.lower()).strip()


def route_keys(r):
    return key(r["steps"][0]), (key(r["target"]), key(r["mechanism"]))


def choice(draw, accepted, raw, omitted):
    ids = accepted["proposed_ids"]
    kept = [r for i, r in enumerate(raw or [], 1) if i not in omitted]
    by_id = dict(zip(ids, kept)) if len(kept) == len(ids) else {}
    options = [r["id"] for r in draw["options"]]
    best, selected = draw["recommended"], draw["selected"]
    scores = {e["route_id"]: e["suitability"] for e in accepted["evaluations"]}
    excluded = Counter()
    if omitted:
        excluded["duplicate_proposal"] = len(omitted)
    eligible = high = 0
    for e in accepted["evaluations"]:
        rid = e["route_id"]
        if e["disposition"] != "retain" or e.get("assessment_source") == "carried_history":
            excluded["retired"] += 1
            continue
        eligible += 1
        if rid != best and scores[best] - scores[rid] > .1 + 1e-12:
            excluded["score_gap"] += 1
        elif rid != best and scores[rid] < .6:
            excluded["score_floor"] += 1
        else:
            high += 1
            if rid in options:
                continue
            reason = "unresolved"
            if by_id:
                first, target = route_keys(by_id[rid])
                for opt in options:
                    step, boundary = route_keys(by_id[opt])
                    if first == step or target == boundary:
                        reason = "same_first_step" if first == step else "same_target_mechanism"
                        break
            excluded[reason] += 1
    rank = options.index(selected) + 1
    result = dict(proposed=len(ids)+len(omitted), eligible=eligible, high_score=high,
                  shortlist=len(options), excluded=excluded, selected=route_id(selected),
                  recommended=route_id(best), alternative=selected != best, rank=rank,
                  gap=round(scores[best]-scores[selected], 6),
                  scores=[scores[r] for r in ids],
                  alternative_p=round(1-draw["options"][0]["probability"], 6))
    if by_id:
        for field, rid in (("chosen_step", selected), ("best_step", best)):
            text = route_keys(by_id[rid])[0]
            result[field] = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]
    return result


def failure(reason):
    for term, label in (("switch requires", "contrast"), ("duplicate", "duplicate"),
                        ("evidence", "evidence"), ("eligible", "eligibility"),
                        ("existing route", "unknown_route"), ("evaluation", "evaluation"),
                        ("new routes", "count"), ("json", "json"), ("stream", "stream"),
                        ("cancel", "cancelled"), ("reserve_solver", "budget"),
                        ("task_model", "task_model"), ("planner v3", "schema")):
        if term in str(reason).lower():
            return label
    return "other"


def audit(lines):
    counts, excluded, triggers = Counter(), Counter(), Counter()
    raw = initial_raw = draw = accepted = None
    omitted, switched, executed, routes = set(), set(), set(), set()
    first, bound, dispatched, first_count = None, None, None, None
    selection_call = None
    for line in lines:
        if not line.endswith(b"\n"):
            continue
        match = EVENT.search(line, 0, 512)
        if not match:
            continue
        name = match.group(1).decode("ascii")
        counts[name] += 1
        if name == "role_response" and draw is None:
            x = json.loads(line)
            if x.get("role") == "semantic_planner":
                raw = proposals(x.get("output"))
                if counts["semantic_planner_started"] == 1 and raw is not None:
                    first_count = len(raw)
        elif name == "semantic_initial_selection" and draw is None:
            draw, initial_raw = json.loads(line), raw
            selection_call = counts["semantic_planner_started"]
        elif name == "semantic_route_selected" and accepted is None:
            x = json.loads(line)
            if x.get("revision") == 1:
                accepted = x
        elif name == "semantic_secondary_proposal_omitted" and selection_call == counts["semantic_planner_started"]:
            x = json.loads(line)
            omitted.update(x.get("indices", [x.get("index")]))
        elif name == "semantic_planner_unavailable":
            excluded[failure(json.loads(line).get("reason"))] += 1
            if draw is None:
                counts["initial_unavailable"] += 1
        elif name == "semantic_route_switched":
            x = json.loads(line)
            switched.add(x["revision"])
            trigger = (x.get("trigger") or {}).get("kind")
            triggers[trigger if trigger in {"monitor_stalled","route_window","rejection_loop",
                     "failed_check_loop","repeated_observation_loop","repeated_failure_family",
                     "completion_review_stalled","repeated_runtime_diagnostic"} else "other"] += 1
            counts["fallback_switch"] += int(x.get("source") == "fallback_last_evaluation")
        elif name == "semantic_route_action" and dispatched is None:
            dispatched = route_id(json.loads(line).get("route_id"))
        elif name == "semantic_route_execution":
            x = json.loads(line)
            if x.get("kind") != "incomplete":
                rid = route_id(x["route_id"])
                if bound is None:
                    bound = rid
                executed.add(x["revision"])
                routes.add(rid)
                counts["repeated"] += int(bool(x.get("repeat")))
        elif name in ("outcome", "background_job_evidence") and first is None:
            e = json.loads(line).get("evidence") or {}
            if (e and not str(e.get("callId")).startswith(("kz-critic-", "kz-rollback-"))
                    and not e.get("nativeToolError") and e.get("executed") is not False
                    and e.get("jobStage") in (None, "final")):
                first = (route_id(e.get("semanticRoute")),)
        elif name == "critic_review":
            counts["critic_accept"] += int(json.loads(line).get("accepted") is True)
        elif name == "monitor_review":
            counts["stalled"] += int(json.loads(line)["review"].get("verdict") == "stalled")
    row = dict(first_proposed=first_count, selection_call=selection_call,
               proposed=None, eligible=None, high_score=None, shortlist=None,
               excluded={}, selected=None, recommended=None, alternative=None,
               first_dispatch=dispatched, first_route=first[0] if first else None,
               has_receipt=bool(first), first_bound=bound, executed_routes=len(routes),
               repeated=counts["repeated"], switches=len(switched), switch_reasons=triggers,
               executed_switches=len(switched & executed), fallback_switches=counts["fallback_switch"],
               planner_calls=counts["semantic_planner_started"], planner_accepted=counts["semantic_plan_accepted"],
               planner_errors=excluded, initial_errors=counts["initial_unavailable"],
               monitor_reviews=counts["monitor_review"], monitor_errors=counts["monitor_unavailable"],
               stalled=counts["stalled"], critic_reviews=counts["critic_review"],
               critic_accept=counts["critic_accept"], critic_errors=counts["critic_unavailable"],
               critic_protocol_errors=counts["critic_protocol_error"],
               critic_checks_unavailable=counts["critic_checks_unavailable"])
    if draw and accepted:
        row.update(choice(draw, accepted, initial_raw, omitted))
    return row


def main():
    if Path.cwd() != ROOT:
        raise RuntimeError("wrong experiment root")
    rows = []
    for shard, lock in PLANS.items():
        base = ROOT / ("v4d-" + shard + "-20261227")
        plan = read(base / "backend-plan.json")
        if base.resolve() != base or plan["id"] != lock or plan["v4"] != SOURCE:
            raise RuntimeError("unexpected experiment")
        points = {p["id"]: p for p in plan["points"]}
        for d in sorted((base / "runs").glob("*/*/delta_v4/attempt-*")):
            pid, n = d.parents[2].name, int(d.parents[1].name)
            point = points[pid]
            task = point["task"]
            if (not re.fullmatch(r"[a-zA-Z0-9_.-]+", task) or not re.fullmatch("[a-f0-9]+", pid)
                    or d.resolve() != d or not 0 <= n < plan["repeats"]):
                raise RuntimeError("bad branch identity")
            row = dict(shard=shard, point=pid, task=task, n=n, attempt=int(d.name[8:]),
                       bench="SWE-Verified" if shard != "tba" else
                       {"tb21":"TB2.1","appworld":"AppWorld"}[point["benchmark"]], score=None)
            grade = d / "official.json"
            if grade.is_file():
                g = read(grade)
                if (g["plan"],g["method"],g["point"],g["task"],g["repeat"]) != (
                        lock,"delta_v4d",pid,task,n) or g["score"] not in (0,1):
                    raise RuntimeError("wrong score identity")
                row["score"] = int(g["score"])
            audit_dir = d / "audit"
            logs = list((audit_dir / "device/kz").glob("*.jsonl"))
            if len(logs) == 1:
                with logs[0].open("rb") as stream:
                    row.update(audit(stream))
            else:
                row.update(audit(()), log_count=len(logs))
            proof = audit_dir / "first-checked.json"
            row["first_verified"] = proof.is_file()
            row["first_active"] = route_id(read(proof).get("active")) if row["first_verified"] else None
            rows.append(row)
    print(json.dumps(rows, separators=(",", ":"), allow_nan=False))


if __name__ == "__main__":
    main()
