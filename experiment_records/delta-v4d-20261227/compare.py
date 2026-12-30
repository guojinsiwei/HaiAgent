"""Five-arm checkpoint comparison. No model calls.

python -B compare.py --fetch    # read-only SSH, cache only derived features
python -B compare.py            # local replay; write only into comparison/

The historical four-arm archive stays immutable. Match repeat indices before
counting scores. The behavioral estimand weights eligible checkpoints equally.
"""
import argparse
import collections
import csv
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
from statistics import mean
import subprocess
import sys


HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "rollout-metrics-20261227"
OUT = HERE / "comparison"
CACHE = OUT / "v4d-features.json.gz"
REMOTE = "/EXAMPLE_WORKSPACE/motivation-classics-20261220"
NEW = "delta_v4d"
LOCK = {
    "extract.py": "3b2f4d42a5486875b199f25d16519da76c685fe87776d8177914bb91a050ce3e",
    "metrics.py": "19d1cc97a2d62f32c6612830437fb7dcc256fdd784da86aef88a2363406c4a7f",
    "features.json.gz": "df0d2dbe1424cebe77a1f64e839a1a59c5a2f2e4c09e0f0ef1b23430d50cd2c8",
}


def require(ok, label):
    if not ok:
        raise ValueError(label)


def frozen(name):
    raw = (OLD / name).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == LOCK[name], "historical file changed: " + name)
    return raw


def evaluator():
    # Isolate the extended arm list from all other analyses in this interpreter.
    spec = importlib.util.spec_from_file_location("four_arm_metrics", OLD / "metrics.py")
    mod = importlib.util.module_from_spec(spec)
    exec(compile(frozen("metrics.py"), str(spec.origin), "exec"), mod.__dict__)
    mod.ARMS = (*mod.ARMS, NEW)
    return mod


# Reuse the exact signature(), steps(), patch_features() and take() functions.
# Register the new plan under the original wire arm. Relabel after extraction.
SCAN = r'''
plans={}
for shard in ("swe0","swe1","tba"):
    b=P("v4d-"+shard+"-20261227")
    if not (b/"backend-plan.json").is_file():
        continue
    assert b.resolve()==P.cwd()/b and __debug__
    plan=read(b/"backend-plan.json")
    serial=lambda x:json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
    assert plan["id"]==sha(serial({k:v for k,v in plan.items() if k!="id"}))
    assert plan["method"]=="delta_v4d" and plan["arms"]==["delta_v4"]
    assert plan["temperature"]["delta_v4"]==1.2 and plan["auxiliary_temperature"]==.3
    assert plan["repeats"]==(5 if shard=="tba" else 10)
    assert len(plan["points"])==(10 if shard=="tba" else 5)
    plans[shard]=dict(plan=plan["id"],source=plan["v4"])
    for p in plan["points"]:
        task=p["task"]
        sources[b.name,task]=(plan,p)
        for n in range(plan["repeats"]):
            base=b/"runs"/p["id"]/str(n)/"delta_v4"
            grades=list(base.glob("attempt-*/official.json"))
            assert len(grades)<=1,("duplicate official scores",task,n)
            if not grades:
                continue
            d=grades[0].parent
            assert d.resolve()==P.cwd()/d and re.fullmatch(r"attempt-\d+",d.name)
            g=read(grades[0]); ident=read(d/"audit/device/identity.json")
            assert g["method"]=="delta_v4d" and int(d.name.split("-")[1])==g["attempt"]
            assert ident["experiment"]==plan["id"] and ident["source"]==plan["v4"]
            assert ident["config"]["routeDiversity"] and ident["observations"]==plan["observations"][p["id"]]
            take(d,task,n,"delta_v4")
            rows[-1].update(arm="delta_v4d",plan=plan["id"],source=plan["v4"])
sys.stdout.buffer.write(gzip.compress(json.dumps(dict(rows=rows,plans=plans),separators=(",",":")).encode()))
'''


def fetch():
    code, sep, _ = frozen("extract.py").partition(b"for t,n,arm,expected,path in TABLES[0]:")
    require(sep, "no frozen extractor boundary")
    result = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=12", "-o", "StrictHostKeyChecking=yes",
         "research-host.invalid", "cd " + REMOTE + " && python3 -B -"],
        input=code + SCAN.encode("ascii"), stdout=subprocess.PIPE, check=True, timeout=300)
    return json.loads(gzip.decompress(result.stdout))


def matched(history, latest, arms):
    by_slot = collections.defaultdict(dict)
    reference = {}
    for row in history + latest:
        task, n, arm = row["task"], row["repeat"], row["arm"]
        mark = tuple(row[k] for k in ("bench", "point", "cut", "observations"))
        if arm != NEW:
            reference.setdefault(task, mark)
        require(reference.get(task) == mark, "changed checkpoint: " + task)
        require(type(n) is int and 0 <= n < (10 if mark[0] == "SWE" else 5), "invalid repeat")
        slot = by_slot[task, n]
        require(arm in arms and arm not in slot and row["score"] in (0, 1), "duplicate or invalid score")
        slot[arm] = row
    require(len(reference) == 20 and all(r["arm"] == NEW for r in latest), "wrong cohort")
    common = collections.defaultdict(dict)
    for (t, n), block in sorted(by_slot.items()):
        if set(block) == set(arms):
            common[t][n] = block
    return common, by_slot


def summarize(common, rows, arms, phase):
    # Frozen summarize() hard-codes four methods. A conditional mean over
    # successful pairs here requires >=2 successes for *each of five* arms.
    out = []
    for label, benchmarks in [("All", {"SWE", "TB2.1", "AppWorld"}), ("SWE+TB", {"SWE", "TB2.1"}),
                              ("SWE", {"SWE"}), ("TB2.1", {"TB2.1"}), ("AppWorld", {"AppWorld"})]:
        slots = [b for block in common.values() for b in block.values() if b[NEW]["bench"] in benchmarks]
        subset = [r for r in rows if r["bench"] in benchmarks]
        eligible = collections.Counter(r["task"] for r in subset if r["success"] >= 2)
        for arm in arms:
            v = [r for r in subset if r["arm"] == arm]
            passed = sum(b[arm]["score"] for b in slots)
            shared = [r["success_distance"] for r in v if eligible[r["task"]] == len(arms)]
            out.append(dict(phase=phase, group=label, arm=arm, common=len(slots), passed=passed,
                            success_rate=passed / len(slots) if slots else None,
                            tasks=len(v), slots=sum(r["n"] for r in v), pairs=sum(r["pairs"] for r in v),
                            **{k: mean(r[k] for r in v) if v else None
                               for k in ("D", "pass1", "pass2", "P2", "V", "baseline", "residual")},
                            multiple_success_tasks=sum(r["success"] >= 2 for r in v),
                            both_success_support=len(shared), D_success_common=mean(shared) if shared else None))
    return out


def analyze(batch):
    m = evaluator()
    history = json.loads(gzip.decompress(frozen("features.json.gz")))["rows"]
    latest = batch["rows"]
    require(len({r["source"] for r in latest}) <= 1, "mixed v4D releases")
    common, slots = matched(history, latest, m.ARMS)
    rows, pairs = m.evaluate(common)
    phase = "complete" if len(latest) == 150 else "partial"
    summary = summarize(common, rows, m.ARMS, phase)
    used = {(r["task"], i) for r in pairs for i in (r["i"], r["j"])}
    coverage = []
    versions = collections.Counter()
    for (t, n), block in sorted(slots.items()):
        reason = ("missing_score" if len(block) < len(m.ARMS)
                  else "empty_prefix" if not all(x["actions"] for x in block.values())
                  else "used" if (t, n) in used else "one_repeat")
        coverage.append(dict(phase=phase, task=t, repeat=n, status=reason,
                             **{a: block[a]["score"] if a in block else None for a in m.ARMS}))
        if reason != "missing_score":
            for a, r in block.items():
                for z in r["versions"]:
                    versions[(a, *z[:-1])] += z[-1]
    header = ("arm", "endpoint", "requested", "returned", "version", "snapshot",
              "fingerprint", "temperature", "role")
    models = [dict(zip(header, k), requests=v) for k, v in versions.items()]
    return dict(summary=summary, coverage=coverage, by_checkpoint=rows, pairs=pairs, models=models)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="read new score features from research-host.invalid")
    opts = parser.parse_args()
    if not opts.fetch and not CACHE.exists():
        parser.error("no cached v4D scores; use --fetch once to populate comparison/")
    batch = fetch() if opts.fetch else json.loads(gzip.decompress(CACHE.read_bytes()))
    tables = analyze(batch)
    OUT.mkdir(exist_ok=True)
    if opts.fetch:
        if CACHE.exists():
            old = json.loads(gzip.decompress(CACHE.read_bytes()))
            now = {(x["task"], x["repeat"]): x for x in batch["rows"]}
            require(all(now.get((x["task"], x["repeat"])) == x for x in old["rows"]),
                    "historical score disappeared or changed; preserved previous cache")
        tmp = CACHE.with_suffix(".tmp")
        tmp.write_bytes(gzip.compress(json.dumps(batch, separators=(",", ":")).encode(), mtime=0))
        os.replace(tmp, CACHE)
    for name, records in tables.items():
        dst = OUT / (name + ".csv")
        with dst.open("w", newline="", encoding="utf-8-sig") as file:
            if records:
                writer = csv.DictWriter(file, fieldnames=list(records[0]))
                writer.writeheader()
                writer.writerows(records)
    print("阶段性" if len(batch["rows"]) < 150 else "已收齐", f'v4D {len(batch["rows"])}/150',
          dict(collections.Counter(r["status"] for r in tables["coverage"])))
    print("method | pass/common | behavior tasks/slots/pairs | D | pass2 | P2 | V | D_success_common (support)")
    for r in tables["summary"]:
        if r["group"] == "All":
            print(r["arm"], f'{r["passed"]}/{r["common"]}', f'{r["tasks"]}/{r["slots"]}/{r["pairs"]}',
                  *(round(r[k], 4) if r[k] is not None else "-" for k in ("D", "pass2", "P2", "V", "D_success_common")),
                  f'({r["both_success_support"]})')


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main()
