"""Read-only failed-prefix report. --blind writes a new anonymous batch only.

To score it, pass --labels <batch directory>. In blind/labels.csv, annotate
executed receipts with a point-local direction (or '-' for no new direction),
diagnostic_0_1 and evidence. A blank is always missing. Each arm uses its
first substantive direction and whether any aligned receipt is diagnostic.
"""
import argparse
import csv
import hashlib
import importlib.util
import itertools
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import roll_report as report

DEFAULT = Path(__file__).resolve().parent / "rollout-failed10-20261222"
N = 10
ARMS = report.ARMS


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def slots(rows, expected):
    result = set()
    for row in rows:
        require(isinstance(row, list) and len(row) == 3 and type(row[1]) is int
                and tuple(row) in expected and tuple(row) not in result, "invalid or duplicate slot")
        result.add(tuple(row))
    return result


def validate_design(plan):
    require(plan.get("id") and type(plan["repeats"]) is int and plan["repeats"] == N
            and sorted(plan["arms"]) == sorted(ARMS), "expected ten repeats and three arms")
    points = {p["id"]:p for p in plan["points"]}
    require(points and len(points) == len(plan["points"]) and all(
        re.fullmatch(r"[\w.-]+", pid) and pid not in (".", "..") for pid in points), "invalid points")
    require(len({p["history_hash"] for p in points.values()}) == len(points), "duplicate prefix")
    for point in points.values():
        origin = point.get("origin", {})
        require(origin.get("task") == point["task"]
                and all(type(v) is int and v == 0 for v in (origin.get("score"),point.get("pre_score")))
                and all(t.get("FAIL_TO_PASS",[0,0])[1] > 0 for t in
                        (origin.get("tests",{}),point.get("pre_tests",{}))),
                f"missing failed source or failing breakpoint {point['id']}")
    expected = set(itertools.product(points, range(N), ARMS))
    inherited = slots(plan.get("inherited", []), expected)
    require(not inherited or plan.get("previous") and plan["previous"] != plan["id"], "invalid parent")
    jobs = slots(plan["jobs"], expected)
    require(jobs in (expected, expected - inherited), "missing or inconsistent jobs")
    return points, inherited


def check_records(root, plan, points, inherited, result):
    """Only graded slots enter comparisons. Keep old attempts in their original plan."""
    graded = {}
    for p in result["per_point"]:
        pid = p["id"]
        point = points[pid]
        for arm, group in p["arms"].items():
            for rep, score in enumerate(group["scores"]):
                key = (pid, rep, arm)
                base = root / "runs" / pid / str(rep) / arm
                if score is None:
                    require(key not in inherited, f"missing inherited score {key}")
                    continue
                grades = list(base.glob("attempt-*/official.json"))
                require(len(grades) == 1, f"missing or duplicate grade {key}")
                d = grades[0].parent
                old = key in inherited
                linked = any(path.is_symlink() or getattr(path, "is_junction", lambda: False)()
                             for path in (base, d))
                require(linked == old, f"unmatched inherited link {key}")
                ident = dict(task=point["task"], point=pid, repeat=rep, arm=arm,
                             plan=plan["previous"] if old else plan["id"])
                for name in ("started", "solved", "official"):
                    record = report.read(d / f"{name}.json")
                    require(all(type(record.get(k)) is type(v) and record[k] == v
                                for k,v in ident.items()), f"{name} identity mismatch {key}")
                    if name == "started":
                        require(all(record.get(k) == point[src] for k,src in
                                    (("history","history_hash"),("image","image"),("tmp","tmp"))),
                                f"fork mismatch {key}")
                require(record.get("status") == "graded" and record["score"] == score
                        and not (d / "failed.json").exists(), f"invalid grade {key}")
                graded[key] = d
    return graded


def paired_trials(root, points, result):
    audit, seen = defaultdict(Counter), set()
    return {(p["id"],rep): {a:report.collect(root, points[p["id"]], rep, a, audit, seen)
                            for a in ARMS}
            for p in result["per_point"] for rep in p["paired_repeats"]}


def batch_id(batch, plan):
    """Bind labels to one plan and the original anonymous traces, excluding the editable CSV."""
    files = [batch / "private" / "mapping.json", *sorted((batch / "blind").glob("*.json"))]
    return dict(plan=plan["id"], files={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in files})


def labels_summary(batch, plan, points, triples):
    """Validate annotations against their private key and exact aligned actions."""
    require(report.read(batch / "private" / "binding.json") == batch_id(batch, plan),
            "different plan or modified batch")
    mapping = report.read(batch / "private" / "mapping.json")
    require(mapping, "empty or missing blind mapping")
    answers = {}
    with (batch / "blind" / "labels.csv").open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            key = (r["case"], r["group"], int(r["solver_index"]))
            require(key not in answers, "duplicate annotation")
            answers[key] = r
    seen, rows = set(), []
    for case, m in mapping.items():
        key = (m["point"],m["repeat"])
        require(type(key[1]) is int and key in triples and key not in seen
                and m["task"] == points[key[0]]["task"], "unknown or duplicate blind case")
        seen.add(key)
        group = m["groups"]
        require(sorted(v["arm"] for v in group.values()) == sorted(ARMS), "invalid blind groups")
        exported = report.read(batch / "blind" / (case + ".json"))["groups"]
        for letter, item in group.items():
            arm = item["arm"]
            trial = triples[key][arm]
            require(trial.folder.name == item["attempt"], "stale blind attempt")
            require(exported[letter] == [dict(index=i,receipt=trial.actions.get(i))
                                         for i in report.aligned(triples[key])], "trace changed")
            observations = []
            for i in report.aligned(triples[key]):
                r = answers.pop((case,letter,i), None)
                actual = bool(trial.actions.get(i))
                require(r and r["has_receipt"] == str(int(actual)), "unmatched receipt")
                direction = r["direction"].strip()
                value = r["diagnostic_0_1"].strip()
                evidence = r["evidence"].strip()
                require(value in ("","0","1"), "invalid diagnostic label")
                if not actual:
                    require(not (direction or value), "cannot label absent action")
                else:
                    observations.append((direction,value,evidence))
            if observations and all(d and v and e for d,v,e in observations):
                rows.append(dict(task=m["task"], point=key[0], repeat=key[1], arm=arm,
                                 route=next((d for d,_,_ in observations if d != "-"),None),
                                 diagnostic=any(v == "1" for _,v,_ in observations),score=trial.score))
    require(not answers, "extraneous annotation")
    # Load privately so the old five-repeat study remains unchanged.
    spec = importlib.util.spec_from_file_location("compare10",Path(__file__).with_name("roll_compare.py"))
    compare = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(compare)
    compare.REPEATS = N
    stats = compare.summarize(rows)
    return dict(status="complete" if stats["points"] == len(points) else "partial" if rows else "unannotated",
                labeled_slots=len(rows), complete_points=stats["points"],
                estimates=stats if stats["points"] else None)


def summarize(root=DEFAULT, blind=False, labels=None):
    root = Path(root).resolve()
    plan = report.read(root / "design.json")
    points, inherited = validate_design(plan)
    result = report.summarize(root)
    graded = check_records(root, plan, points, inherited, result)
    for row in result["per_point"]:
        p = points[row["id"]]
        row["breakpoint"] = dict(source=p["source"], cut=p["cut"], reason=p["reason"],
            evidence=p["evidence"], source_score=p["origin"]["score"], pre_score=p["pre_score"],
            source_failed=p["origin"]["tests"]["FAIL_TO_PASS"][1], pre_failed=p["pre_tests"]["FAIL_TO_PASS"][1])
    state = report.read(root / "state.json")
    require(not state or state.get("plan") == plan["id"], "unrelated scheduler")
    total = N * len(points) * len(ARMS)
    result["progress"] = dict(total=total, scored=len(graded), inherited=len(inherited),
        new_scored=len(graded)-len(inherited), unscored=total-len(graded), triple_target=N*len(points),
        complete_points=sum(len(p["paired_repeats"]) == N for p in result["per_point"]),
        scheduler={k:state[k] for k in ("at","phase","pending","failed","accounted_bound_cny") if k in state},
        active=len(state["active"]) if "active" in state else None)
    result["semantic"] = dict(status="unannotated",labeled_slots=0,complete_points=0,estimates=None)
    if blind or labels is not None:
        triples = paired_trials(root,points,result)
        if labels is not None:
            result["semantic"] = labels_summary(Path(labels),plan,points,triples)
        if blind:
            require(triples, "no matched triples to export")
            result["blind"] = report.blind_export(root,points,triples)
            batch = Path(result["blind"]["batch"])
            report.write_json(batch / "private" / "binding.json",batch_id(batch,plan))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=DEFAULT)
    parser.add_argument("--blind",action="store_true")
    parser.add_argument("--labels",type=Path)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(summarize(args.root,args.blind,args.labels),ensure_ascii=False,allow_nan=False))
