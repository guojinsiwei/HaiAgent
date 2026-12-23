"""Offline rollout report. Read-only unless --blind creates a new analysis batch."""
import argparse
import csv
import json
import re
import secrets
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from statistics import mean


DEFAULT = Path(__file__).resolve().parent / "rollout-20261222"
ARMS = ("high", "rb", "delta")
PAIRS = [(a, b, f"{a}-{b}") for a, b in combinations(ARMS, 2)]
LIMIT = 10


def read(path):
    return json.loads(path.read_bytes()) if path.is_file() else {}


def records(path, issues):
    if not path.is_file():
        return
    with path.open("rb") as f:
        for raw in f:
            if not raw.strip():
                continue
            try:
                yield json.loads(raw)
            except (ValueError, UnicodeError):
                if raw.endswith(b"\n"):
                    raise
                issues["partial_" + path.name] += 1


def brief(s):
    return re.sub(r"(?i)sk-[a-z0-9_-]+|bearer\s+\S+", "[masked]", str(s))[:160]


def totals(counts):
    return {k: round(v, 9) if isinstance(v, float) else v for k, v in counts.items()}


def usage(folder, audit, seen):
    # A transport error can have a billed response. A start with no terminal
    # record is a pending reservation. Do not turn either into a zero-cost call.
    last = {}
    for r in records(folder / "physical.jsonl", audit["issues"]):
        uid = r["uid"]
        if uid in seen:
            raise ValueError(f"physical UID reused across attempts at {folder}")
        if uid in last and last[uid]["event"] != "start" and last[uid] != r:
            raise ValueError(f"conflicting terminal records at {folder}")
        last[uid] = r
    seen.update(last)
    c = Counter(attempts=1, calls=len(last), known_tokens=0, known_cny=0)
    if not last:
        c["no_calls_logged"] += 1
    for r in last.values():
        state = r["event"]
        if state not in ("ok", "start", "error"):
            raise ValueError(f"unknown physical event at {folder}")
        role = r.get("role") or "?"
        c["pending" if state == "start" else state] += 1
        audit["roles"][role] += 1
        if r.get("attempt", 1) > 1:
            c["retries"] += 1
        if state == "start":
            c["pending_reserved_cny"] += r["reserve"]
            continue
        audit["http"][str(r.get("http") or "no_response")] += 1
        if state == "error":
            audit["errors"][brief(r.get("error"))] += 1
        if r.get("posted", state == "ok"):
            c["posted"] += 1
        if r.get("unknown"):
            c["unknown"] += 1
            c["unknown_reserved_cny"] += r.get("charge", r.get("reserve", 0))
        elif r.get("charge") is not None:
            c["known_cny"] += r["charge"]
        else:
            c["missing_cost"] += 1
        if type(r.get("tokens")) is int:
            c["known_tokens"] += r["tokens"]
            reasoning = r.get("reasoning_tokens")
            if type(reasoning) is int and 0 <= reasoning <= r["tokens"]:
                c["reasoning_tokens"] += reasoning
            else:
                c["missing_reasoning_counter"] += 1
            audit["tokens_by_role"][role] += r["tokens"]
        elif r.get("posted", state == "ok") or r.get("unknown"):
            c["missing_usage"] += 1
        # Keep model/version/fingerprint combinations intact across all roles.
        signature = tuple(r.get(k) for k in MODEL_FIELDS)
        audit["versions"][signature] += 1
    return c


MODEL_FIELDS = ("provider", "endpoint", "group", "requested", "returned", "version", "snapshot", "fingerprint")


def audit_view(audit):
    variants = []
    for signature, n in audit["versions"].items():
        row = dict(zip(MODEL_FIELDS, signature))
        if row["returned"] and not (row["version"] or row["snapshot"]):
            row["version_note"] = "具体版本未披露"
        variants.append(dict(row, calls=n))
    return {**audit, "versions": variants}


@dataclass
class Trial:
    folder: Path
    score: int
    turns: int
    actions: dict
    meter: Counter


def collect(root, point, rep, arm, audit, seen):
    base = root / "runs" / point["id"] / str(rep) / arm
    official, status = None, "waiting"
    for folder in sorted(base.glob("attempt-*")):
        if not folder.is_dir():
            continue
        official_file = folder / "official.json"
        has_grade = official_file.is_file()
        grade = read(official_file) if has_grade else None
        solved = read(folder / "solved.json")
        failure = read(folder / "failed.json")
        c = usage(folder, audit, seen)
        actions, inferred = {}, 0
        for row in records(folder / "events.jsonl", audit["issues"]):
            kind = row["type"]
            if kind == "controller":
                for e in row.get("events", []):
                    k = e["event"]
                    if k == "roll_initial_plan":
                        audit["planner"]["natural" if e["natural"] else "scheduled"] += 1
                        audit["planner"]["accepted" if e["accepted"] else "invalid"] += 1
                    if k.endswith(("_invalid", "_unavailable")):
                        audit["issues"][k] += 1
            if kind == "model" and row.get("role", "solver") == "solver":
                inferred = max(inferred, row["index"] + 1)
            if kind not in ("tool", "refusal"):
                continue
            i = row["index"]
            inferred = max(inferred, i + 1)
            c[kind] += 1
            if i < LIMIT:
                if i in actions or i < 0:
                    raise ValueError(f"ambiguous solver index {i} at {folder}")
                if kind == "tool":
                    actions[i] = dict(command=row["command"], returncode=row["returncode"], output=row["output"])
                else:
                    actions[i] = None
        if has_grade:
            if not isinstance(grade, dict):
                raise ValueError(f"malformed official grade at {folder}")
            score = grade.get("score")
            if (official or type(score) is not int or score not in (0, 1)
                    or grade.get("status", "graded") != "graded"
                    or grade.get("arm", arm) != arm or grade.get("task", point["task"]) != point["task"]):
                raise ValueError(f"duplicate or inconsistent official grade at {folder}")
            turns = solved.get("turns", inferred)
            if type(turns) is not int or turns < inferred:
                raise ValueError(f"inconsistent solver turns at {folder}")
            audit["outcomes"][solved.get("status", "missing_solved")] += 1
            official = Trial(folder, score, turns, actions, c)
        else:
            audit["ungraded"].update(c)
            if failure:
                status = "failed"
                audit["failures"][brief(failure.get("error") or failure.get("kind"))] += 1
            elif (folder / "grade-error.json").is_file():
                status = "grade_error"
            elif solved:
                status = "awaiting_grade"
            else:
                status = "unfinished"
    audit["slots"]["scored" if official else status] += 1
    return official


def aligned(triple):
    return range(min(LIMIT, *(t.turns for t in triple.values())))


def command_text(triples):
    # Keep the original solver indices. Never slide a later action into a gap.
    c = Counter(aligned_turns=0, all_executed=0, any_difference=0)
    for triple in triples:
        for i in aligned(triple):
            c["aligned_turns"] += 1
            if not all(t.actions.get(i) for t in triple.values()):
                c["excluded_turns"] += 1
                for a, t in triple.items():
                    if i not in t.actions:
                        c[a + "_missing"] += 1
                    elif t.actions[i] is None:
                        c[a + "_refusal"] += 1
                continue
            c["all_executed"] += 1
            commands = {a:t.actions[i]["command"] for a, t in triple.items()}
            c["any_difference"] += len(set(commands.values())) > 1
            for a, b, name in PAIRS:
                c[name] += commands[a] != commands[b]
    return c


def point_command_rates(per_point):
    # The denominator is always the same set of fully executed, aligned
    # solver slots for the three arms, including for each pair of strings.
    eligible = [p["command_text"] for p in per_point if p["command_text"]["all_executed"]]
    rates = {k: round(mean(c[k] / c["all_executed"] for c in eligible), 6) if eligible else None
             for k in ["any_difference", *(name for _, _, name in PAIRS)]}
    return dict(points=len(eligible), rates=rates)


def score_view(rows, points):
    # A repeated rollout is nested in a point, and points in the same task
    # share the original issue. Report both equal-point and equal-task means.
    by_point, by_task, c = defaultdict(list), defaultdict(list), Counter()
    for (pid, _), trial in rows.items():
        by_point[pid].append(trial.score)
        c.update(trial.meter)
    for pid, scores in by_point.items():
        by_task[points[pid]["task"]].append(mean(scores))
    return dict(scored=len(rows), passed=sum(t.score for t in rows.values()),
                points=len(by_point), tasks=len(by_task),
                point_mean=round(mean(map(mean, by_point.values())), 6) if rows else None,
                task_mean=round(mean(map(mean, by_task.values())), 6) if rows else None,
                usage=totals(c))


def write_json(path, obj):
    with path.open("x", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)


def blind_export(root, points, triples):
    """One anonymous context per point and separately randomized arms per repeat."""
    batch = root / "analysis" / secrets.token_hex(10)
    blind, private = batch / "blind", batch / "private"
    private.mkdir(mode=0o700, parents=True)
    blind.mkdir(mode=0o700)
    goals = {t["task"]:t["goal"] for t in read(root.parent / "data" / "tasks.json")}
    mapping, contexts = {}, {}
    keys = list(triples)
    rng = secrets.SystemRandom()
    rng.shuffle(keys)
    with (blind / "labels.csv").open("x", newline="", encoding="utf-8-sig") as f:
        out = csv.writer(f)
        out.writerow(["case", "group", "solver_index", "has_receipt", "diagnostic_0_1", "direction", "evidence"])
        for pid, rep in keys:
            p = points[pid]
            if pid not in contexts:
                data = read(root / "points" / pid / "prefix.json")
                goal = data.get("goal") or p.get("goal") or goals.get(p["task"])
                context = contexts[pid] = "context-" + secrets.token_hex(6)
                prefix = [dict(index=s.get("index"), command=s["command"], returncode=s["result"]["returncode"],
                               output=s["result"]["output"]) for s in data["prefix"]]
                write_json(blind / (context + ".json"), dict(goal=goal, prefix=prefix))
            case = "case-" + secrets.token_hex(6)
            triple = triples[pid, rep]
            arms = list(ARMS)
            rng.shuffle(arms)
            traces, key = {}, {}
            for label, arm in zip("ABC", arms):
                trial = triple[arm]
                key[label] = dict(arm=arm, attempt=trial.folder.name)
                traces[label] = []
                for i in aligned(triple):
                    receipt = trial.actions.get(i)
                    traces[label].append(dict(index=i, receipt=receipt))
                    out.writerow([case, label, i, int(receipt is not None), "", "", ""])
            write_json(blind / (case + ".json"), dict(context=contexts[pid], groups=traces))
            mapping[case] = dict(point=pid, task=p["task"], repeat=rep, context=contexts[pid], groups=key)
    write_json(private / "mapping.json", mapping)
    return dict(batch=str(batch), contexts=len(contexts), cases=len(mapping))


def summarize(root=DEFAULT, blind=False):
    root = Path(root).resolve()
    if not (root / "design.json").is_file():
        raise FileNotFoundError(root / "design.json")
    design = read(root / "design.json")
    points = {p["id"]:p for p in design["points"]}
    if (len(points) != len(design["points"]) or sorted(design["arms"]) != sorted(ARMS)
            or type(design["repeats"]) is not int or design["repeats"] < 1
            or any(not re.fullmatch(r"[\w.-]+", pid) or pid in (".","..") for pid in points)):
        raise ValueError("invalid rollout design")
    repeats = range(design["repeats"])
    arms, scored, seen = {}, {}, set()
    for a in ARMS:
        audit = defaultdict(Counter)
        scores = scored[a] = {}
        for pid, point in points.items():
            for rep in repeats:
                trial = collect(root, point, rep, a, audit, seen)
                if trial:
                    scores[pid, rep] = trial
        audit["ungraded"] = totals(audit["ungraded"])
        arms[a] = dict(official=score_view(scores, points), **audit_view(audit))
    common = set.intersection(*(set(rows) for rows in scored.values()))
    triples = {k:{a:scored[a][k] for a in ARMS} for k in sorted(common)}
    paired = {a:score_view({k:r[a] for k, r in triples.items()}, points) for a in ARMS}
    for a in ARMS:
        unmatched = {k:t for k,t in scored[a].items() if k not in common}
        arms[a]["unpaired_official"] = score_view(unmatched, points)
    per_point = []
    for pid, p in points.items():
        matched = [i for i in repeats if (pid,i) in common]
        rows = [triples[pid,i] for i in matched]
        groups = {}
        for a in ARMS:
            scores = [scored[a][pid,i].score if (pid,i) in scored[a] else None for i in repeats]
            groups[a] = dict(scores=scores, paired_passed=sum(scores[i] for i in matched),
                             paired_known_tokens=sum(row[a].meter["known_tokens"] for row in rows))
        per_point.append(dict(id=pid, task=p["task"], kind=p.get("kind"), paired_repeats=matched,
                              arms=groups, command_text=command_text(rows)))
    result = dict(design=design.get("id"), points=len(points), tasks=len({p["task"] for p in points.values()}),
                  repeats=len(repeats), arms=arms, per_point=per_point,
                  paired=dict(triples=len(common), arms=paired, command_text=command_text(triples.values()),
                              command_text_point_mean=point_command_rates(per_point)))
    if blind:
        result["blind"] = blind_export(root, points, triples)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT)
    parser.add_argument("--blind", action="store_true", help="export matched cases and a separate private mapping")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(summarize(args.root, args.blind), ensure_ascii=False, separators=(",", ":"), allow_nan=False))
