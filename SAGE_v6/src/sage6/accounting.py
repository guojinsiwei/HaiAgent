"""Reconcile five-role method usage separately from experiment assistance."""
import argparse
import json
from pathlib import Path

from .core import ROLES


def summarize_provider(path):
    submitted, responses, seen = {}, {}, set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            event = json.loads(line)
            if event["event"] not in {"submitted","response","request","reply"}:
                continue
            seq = event.get("seq",event.get("number"))
            if event["event"] in {"submitted","request"}:
                if seq in submitted or event["role"] not in {*ROLES,"repair"}:
                    raise ValueError("duplicate request or unknown accounting role")
                submitted[seq] = event["role"]
            elif event["event"] in {"response","reply"}:
                if seq not in submitted or seq in seen:
                    raise ValueError("unmatched or duplicate response")
                seen.add(seq)
                usage = event.get("usage") or {}
                if event["event"] == "reply":
                    a,b = event.get("input_tokens"),event.get("output_tokens")
                    usage = dict(prompt_tokens=a,completion_tokens=b,total_tokens=a+b if a is not None and b is not None else None)
                if all(type(usage.get(k)) is int for k in ("prompt_tokens","completion_tokens","total_tokens")):
                    if usage["total_tokens"] != usage["prompt_tokens"] + usage["completion_tokens"]:
                        raise ValueError("inconsistent provider usage")
                    responses[seq] = usage
    result = {}
    for label, allowed in (("project",set(ROLES)),("assistance",{"repair"}), ("total",{*ROLES,"repair"})):
        ids = [seq for seq,role in submitted.items() if role in allowed]
        known = [responses[seq] for seq in ids if seq in responses]
        missing = len(ids)-len(known)
        result[label] = dict(calls=len(ids),unknown_calls=missing,
            known_input_tokens=sum(u["prompt_tokens"] for u in known),
            known_output_tokens=sum(u["completion_tokens"] for u in known),
            known_tokens=sum(u["total_tokens"] for u in known),
            tokens=None if missing else sum(u["total_tokens"] for u in known))
    return result


def totals(cases):
    result = {}
    for group in ("project","assistance","total"):
        rows = [case["accounting"][group] for case in cases]
        result[group] = {k:sum(row[k] for row in rows) for k in
                         ("calls","unknown_calls","known_input_tokens","known_output_tokens","known_tokens")}
        result[group]["tokens"] = None if any(row["tokens"] is None for row in rows) else sum(row["tokens"] for row in rows)
    return result


def snapshot(root):
    """Read one case or one batch; never recursively include retries/archives."""
    root = Path(root)
    paths = sorted((root/"measured").glob("*/grade.json"))
    if (root/"grade.json").exists():
        if paths:
            raise ValueError("ambiguous run directory: contains both a case and measured batch cases")
        paths = [root/"grade.json"]
    cases = []
    for grade_path in paths:
        grade = json.loads(grade_path.read_text(encoding="utf-8"))
        if grade["status"] in {"initializing","running","setup"}:
            continue
        if "elapsed_seconds" not in grade and not (grade_path.parent/"result.json").exists():
            continue
        ledger = next((grade_path.parent/p for p in ("provider.jsonl","events.jsonl","trace/events.jsonl")
                       if (grade_path.parent/p).exists()),grade_path.parent/"provider.jsonl")
        cases.append(dict(task=grade.get("task",grade.get("task_id")),score=grade["score"],status=grade["status"],
                          task_sha256=grade.get("task_sha256"),
                          accounting=summarize_provider(ledger)))
    return dict(completed=len(cases),cases=cases,totals=totals(cases))


def main():
    parser = argparse.ArgumentParser(description="Separate project and experiment-assistance accounting")
    parser.add_argument("--runs",type=Path,required=True)
    parser.add_argument("--baseline",type=Path)
    parser.add_argument("--out",type=Path,required=True)
    args = parser.parse_args()
    report = snapshot(args.runs)
    if args.baseline:
        baseline = {row["task"]:row for row in snapshot(args.baseline)["cases"]}
        old, new = [], []
        for row in report["cases"]:
            prior = baseline.get(row["task"])
            if prior and row["score"] is not None and prior["score"] is not None:
                if row["task_sha256"] != prior["task_sha256"]:
                    raise ValueError("paired task versions differ")
                if row["accounting"]["project"]["tokens"] is not None and prior["accounting"]["project"]["tokens"] is not None:
                    old.append(prior)
                    new.append(row)
        report["paired"] = dict(ids=[r["task"] for r in new],baseline=totals(old),current=totals(new))
    args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report.get("paired",report["totals"]),ensure_ascii=False))


if __name__ == "__main__":
    main()
