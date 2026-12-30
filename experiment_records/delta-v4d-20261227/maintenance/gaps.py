"""Local-only diagnostic decomposition of the unchanged five-arm D.

Run python -B maintenance/gaps.py after compare.py refreshes its feature cache.
Positive gaps mean v4D is more dispersed. Each checkpoint has weight 1/N.
"""
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import runpy
from statistics import mean


HERE = Path(__file__).resolve().parent
C = runpy.run_path(str(HERE.parent / "compare.py"))
NEW = C["NEW"]
BASELINES = ("rb", "high", "eager")
CAPS = (1, 3, 6, 12)


def save(name, records):
    path = HERE / name
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        if not records:
            return
        out = csv.DictWriter(f, fieldnames=list(records[0]))
        out.writeheader()
        for row in records:
            out.writerow({k: round(v, 9) if isinstance(v, float) else v for k, v in row.items()})


def groups(rows, arms, by_task=False):
    """Combine point means, never the underlying dependent pairs."""
    if not rows:
        return
    points = {r["task"] for r in rows}
    keys = [("All", "")]
    keys.extend((b, "") for b in sorted({r["bench"] for r in rows}))
    if by_task:
        keys.extend(sorted({(r["bench"], r["task"]) for r in rows}))
    for b, t in keys:
        block = [r for r in rows if (b == "All" or r["bench"] == b) and (not t or r["task"] == t)]
        keep = [r for r in block if r["arm"] == NEW]
        d = {arm: mean(r["D"] for r in block if r["arm"] == arm) for arm in arms}
        gaps = {"gap_" + a: d[NEW] - d[a] for a in BASELINES}
        row = dict(bench=b, task=t, points=len(keep), slots=sum(x["n"] for x in keep),
                   pairs=sum(x["pairs"] for x in keep), **d, **gaps)
        if by_task:
            for a in BASELINES:
                row["contrib_" + a] = gaps["gap_" + a] * len(keep) / len(points)
        yield row


def analyze(batch):
    m = C["evaluator"]()
    official = C["analyze"](batch)
    history = json.loads(gzip.decompress(C["frozen"]("features.json.gz")))["rows"]
    common, _ = C["matched"](history, batch["rows"], m.ARMS)
    main = list(groups(official["by_checkpoint"], m.ARMS, True))
    if not main:
        return main, [], sum(map(len, common.values()))
    for a in BASELINES:
        for granular in (True, False):
            contribution = sum(r["contrib_" + a] for r in main[1:] if bool(r["task"]) == granular)
            if not math.isclose(contribution, main[0]["gap_" + a], abs_tol=1e-12):
                raise ValueError("gap decomposition does not reconcile")
    # fixed filters every slot by the requested length. fixed12 holds the
    # same 12-action cohort for every shorter window to expose selection effects.
    full = {t: {n: s for n, s in block.items() if all(len(x["actions"]) >= 12 for x in s.values())}
            for t, block in common.items()}
    full = {t: v for t, v in full.items() if len(v) >= 2}
    windows = []
    for scope, data in (("common", common), ("fixed", common), ("fixed12", full)):
        for mode in ("target", "op"):
            for cap in CAPS:
                rows, _ = m.evaluate(data, cap=cap, mode=mode, strict=scope != "common")
                if (scope, mode, cap) == ("common", "target", 12) and rows != official["by_checkpoint"]:
                    raise ValueError("primary D changed")
                for group in groups(rows, m.ARMS):
                    windows.append(dict(scope=scope, mode=mode, cap=cap, **group))
    return main, windows, sum(map(len, common.values()))


def diff(row, field="gap_"):
    return " ".join(f"{row[field + a]:+.4f}" for a in BASELINES)


def main():
    raw = C["CACHE"].read_bytes()
    batch = json.loads(gzip.decompress(raw))
    breakdown, windows, matched = analyze(batch)
    n = len(batch["rows"])
    status = "complete" if n == 150 else "partial"
    metadata = dict(phase=status, graded=n, snapshot=hashlib.sha256(raw).hexdigest()[:16])
    for filename, rows in [("gap_breakdown.csv", breakdown), ("gap_windows.csv", windows)]:
        save(filename, [dict(**metadata, **r) for r in rows])
    if not breakdown:
        print(status, n, "graded; no checkpoint with two usable five-arm repeats")
        return
    top = breakdown[0]
    print(f"{status} {n}/150 v4D | {matched} common scores | {top['slots']} behavior slots | "
          f"{top['points']} points | {top['pairs']} pairs/arm | {metadata['snapshot']}")
    print("Primary D", " ".join(f"{a}={top[a]:.4f}" for a in (NEW, *BASELINES, "delta_v4")))
    print("v4D minus RB / high / EAGer", diff(top))
    print("below_all_three", all(top["gap_" + a] < 0 for a in BASELINES))
    for r in breakdown[1:]:
        if not r["task"]:
            print(f"{r['bench']:10} N={r['points']} contribution", diff(r, "contrib_"))
    for a in BASELINES:
        field = "contrib_" + a
        worst = sorted((r for r in breakdown if r["task"] and r[field] < 0), key=lambda r: r[field])
        print(f"vs {a:5} largest negative contributions",
              " ".join(f"{r['task']}={r[field]:+.4f}" for r in worst[:3]) or "none")
    print("Gap by prefix, each cell in RB / high / EAGer order")
    for scope in ("common", "fixed", "fixed12"):
        for mode in ("target", "op"):
            rows = [r for r in windows if r["bench"] == "All" and r["scope"] == scope and r["mode"] == mode]
            print(f"{scope:8} {mode:6}", " | ".join(
                f"{r['cap']}({r['points']} pts) {diff(r)}" for r in rows) or "insufficient coverage")


if __name__ == "__main__":
    main()
