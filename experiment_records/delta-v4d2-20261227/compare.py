"""Six-arm comparison on the exact 100 slots of the v4D stop snapshot.

python -B compare.py --fetch      Read graded v4D2 features from example-host.
python -B compare.py              Recompute locally from the new cache.
python -B compare.py --self-test  In-memory regression, no SSH or output files.

success_rate uses the common scored slots. D, V, pass2 (at least one pass)
and P2 (both pass) average within checkpoint then across checkpoints. A
missing score is never a failure. A missing action is never a zero distance.
"""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "delta-v4d-20261227"
SNAP = PREVIOUS / "maintenance/at100/snapshot.json.gz"
OUT = HERE / "comparison"
CACHE = OUT / "v4d2-features.json.gz"
NEW = "delta_v4d2"
SNAP_SHA = "20a69267a75df88618a6a018faaa0eeb0cbda5aa02cd020028c8a4fdccf0332b"
CODE_SHA = "351fabf8276bf8f4b0674fe2a525596c3724047c7aa130db4c4b88103f501300"
ALLOW_SHA = "d139d62af73b6bf3c24faadeb0ead1341cb5ce116fe1525b27ee8a90825c3f0a"
GROUPS = ("All", "SWE+TB")
RANKED = ("D", "V", "success_rate", "pass2", "P2")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def locked(path, digest):
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == digest, "archive drift: " + str(path))
    return data


def load_previous():
    path = PREVIOUS / "compare.py"
    spec = importlib.util.spec_from_file_location("v4d_snapshot_comparison", path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(locked(path, CODE_SHA), str(path), "exec"), module.__dict__)
    return module


old = load_previous()
metrics = old.evaluator()
HISTORICAL = metrics.ARMS
metrics.ARMS = ARMS = (*HISTORICAL, NEW)


def snapshot():
    rows = json.loads(gzip.decompress(locked(SNAP, SNAP_SHA)))["rows"]
    allowed = json.loads(locked(HERE / "allowlist.json", ALLOW_SHA))
    require(len(rows) == len(allowed) == 100 and
            {(r["point"], r["repeat"]) for r in rows} ==
            {(x["point"], x["repeat"]) for x in allowed}, "deployment differs from stop snapshot")
    return rows


# Insert only the frozen checkpoint identities and requested repeat numbers.
# The complete historical extraction functions run unchanged on the server.
SCAN = r'''
assert __debug__ and str(P.cwd()) == REMOTE
plans = {}
for shard, expected in sorted(wanted.items()):
    b=P("v4d2-"+shard+"-20261227")
    if not (b/"backend-plan.json").is_file():
        continue
    assert b.resolve()==P.cwd()/b
    plan=read(b/"backend-plan.json")
    serial=lambda x:json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
    assert plan["id"]==sha(serial({k:v for k,v in plan.items() if k!="id"}))
    assert plan["experiment"]==b.name and plan["method"]=="delta_v4d2"
    assert plan["arms"]==["delta_v4"] and plan["wire_arm"]=="delta_v4"
    roster={(pid,n) for pid,spec in expected.items() for n in spec["repeats"]}
    assert plan["allowlist"]==ALLOW_SHA and len(roster)==len(plan["jobs"])
    assert roster=={(j["point"],j["repeat"]) for j in plan["jobs"]}
    if RELEASE:
        assert plan["manifest"]==RELEASE
    assert plan["temperature"]["delta_v4"]==1.2 and plan["auxiliary_temperature"]==.3
    assert plan["turns"]==200 and plan["thinking"]=="disabled"
    assert plan["cfg"]["model"]=="deepseek-flash" and plan["cfg"]["group"]=="DeepSeek official"
    assert plan["route"]=="offline-peer-8.invalid" and plan["endpoint"]=="https://api.deepseek.com/v1/chat/completions"
    assert plan["fingerprint"]=="73542ed2c8053d571c85d712aa4ac397"
    points={p["id"]:p for p in plan["points"]}
    assert len(points)==len(plan["points"]) and set(points)==set(expected)
    plans[shard]=dict(plan=plan["id"],source=plan["v4"])
    for pid, spec in sorted(expected.items()):
        p=points[pid]
        task=p["task"]
        assert (task,p.get("cut"),plan["observations"][pid])==(spec["task"],spec["cut"],spec["observations"])
        sources[b.name,task]=(plan,p)
        for n in sorted(spec["repeats"]):
            base=b/"runs"/pid/str(n)/"delta_v4"
            grades=list(base.glob("attempt-*/official.json"))
            assert len(grades)<=1,("duplicate official scores",task,n)
            if not grades:
                continue
            d=grades[0].parent
            assert d.resolve()==P.cwd()/d and re.fullmatch(r"attempt-\d+",d.name)
            g=read(grades[0]); ident=read(d/"audit/device/identity.json")
            assert g["method"]=="delta_v4d2" and int(d.name.split("-")[1])==g["attempt"]
            assert ident["experiment"]==plan["id"] and ident["source"]==plan["v4"]
            assert ident["config"]["routeDiversity"] and ident["observations"]==spec["observations"]
            take(d,task,n,"delta_v4")
            rows[-1].update(arm="delta_v4d2",plan=plan["id"],source=plan["v4"])
sys.stdout.buffer.write(gzip.compress(json.dumps(dict(rows=rows,plans=plans),separators=(",",":")).encode()))
'''


def scanner():
    wanted = defaultdict(dict)
    for r in snapshot():
        shard = r["folder"].split("/")[0].split("-")[1]
        entry = wanted[shard].setdefault(r["point"], dict(task=r["task"], cut=r["cut"],
                                         observations=r["observations"], repeats=[]))
        entry["repeats"].append(r["repeat"])
    raw, sep, _ = old.frozen("extract.py").partition(b"for t,n,arm,expected,path in TABLES[0]:")
    require(sep and set(wanted) == {"swe0", "swe1", "tba"}, "invalid scanner inputs")
    release = HERE / "delta-v4d2-rc1.json"
    digest = hashlib.sha256(release.read_bytes()).hexdigest() if release.exists() else None
    data = "REMOTE=%r\nALLOW_SHA=%r\nRELEASE=%r\nwanted=%s\n" % (
        old.REMOTE, ALLOW_SHA, digest, json.dumps(wanted, ensure_ascii=True))
    return raw + b"\n" + (data + SCAN).encode("ascii")


def fetch():
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=12", "-o",
           "StrictHostKeyChecking=yes", "research-host.invalid", "cd " + old.REMOTE + " && python3 -B -"]
    result = subprocess.run(cmd, input=scanner(), stdout=subprocess.PIPE, check=True, timeout=300)
    return json.loads(gzip.decompress(result.stdout))


def matched(latest):
    sample = snapshot()
    slots = {(r["task"], r["repeat"]): r for r in sample}
    frozen = json.loads(gzip.decompress(old.frozen("features.json.gz")))["rows"]
    history = [r for r in frozen if (r["task"], r["repeat"]) in slots]
    _, blocks = old.matched(history, sample, HISTORICAL)
    require(len(blocks) == len(slots) == 100, "missing snapshot slot")
    require(len({r["source"] for r in latest}) <= 1, "mixed v4D2 releases")
    for row in latest:
        key = row["task"], row["repeat"]
        require(key in slots and type(row["repeat"]) is int and row["arm"] == NEW
                and NEW not in blocks[key] and row["score"] in (0, 1), "foreign or duplicate score")
        require(all(row[k] == slots[key][k] for k in ("bench", "point", "cut", "observations")),
                "checkpoint drift")
        blocks[key][NEW] = row
    common = defaultdict(dict)
    for (t, n), block in sorted(blocks.items()):
        if set(block) == set(ARMS):
            common[t][n] = block
    return common, blocks


def rankings(summary):
    # Competition ranks. No rank for an unsupported estimate.
    out = []
    for group in GROUPS:
        members = [r for r in summary if r["group"] == group]
        for r in members:
            ranks = {}
            for k in RANKED:
                ranks["rank_" + k] = None if r[k] is None else 1 + sum(
                    x[k] is not None and x[k] > r[k] + 1e-12 for x in members)
            out.append(dict(r, **ranks))
    return out


def analyze(batch):
    latest = batch["rows"]
    common, blocks = matched(latest)
    rows, pairs = metrics.evaluate(common)
    phase = "complete" if len(latest) == 100 else "partial" if latest else "empty"
    summary = old.summarize(common, rows, ARMS, phase)
    joint = Counter()
    for task in common.values():
        for block in task.values():
            if all(r["score"] for r in block.values()):
                bench = block[NEW]["bench"]
                joint["All"] += 1
                joint[bench] += 1
                if bench != "AppWorld":
                    joint["SWE+TB"] += 1
    for r in summary:
        count = joint[r["group"]]
        r.update(all_six_passed=count, all_six_rate=count/r["common"] if r["common"] else None)
    used = {(p["task"], n) for p in pairs for n in (p["i"], p["j"])}
    coverage, versions = [], Counter()
    for (t, n), block in sorted(blocks.items()):
        missing = [a for a in ARMS if a not in block]
        reason = ("missing_score" if missing else "empty_prefix" if not all(
                  r["actions"] for r in block.values()) else "used" if (t, n) in used else "one_repeat")
        coverage.append(dict(phase=phase, task=t, repeat=n, status=reason, missing="|".join(missing),
                             **{a: block[a]["score"] if a in block else None for a in ARMS}))
        if not missing:
            for a, r in block.items():
                for z in r["versions"]:
                    versions[(a, *z[:-1])] += z[-1]
    header = ("arm", "endpoint", "requested", "returned", "version", "snapshot",
              "fingerprint", "temperature", "role")
    models = [dict(zip(header, k), requests=v) for k, v in versions.items()]
    return dict(summary=summary, rankings=rankings(summary), coverage=coverage,
                by_checkpoint=rows, pairs=pairs, models=models)


def self_test():
    # Clone old derived features in memory only. All matching and all metrics
    # must then exactly reproduce the archived stop decision, including ties.
    compile(scanner(), "<read-only scan>", "exec")
    data = [dict(x, arm=NEW) for x in snapshot()]
    full = analyze(dict(rows=data))
    decision = json.loads((SNAP.parent / "decision.json").read_bytes())
    for r in full["rankings"]:
        a = old.NEW if r["arm"] == NEW else r["arm"]
        if r["group"] == "All":
            require((r["common"],r["pairs"],r["passed"]) == (97,188,decision["pass_common"][a])
                    and abs(r["D"]-decision["D"][a]) < 1e-12, "snapshot regression")
        require(0 <= r["V"] <= r["P2"] <= r["pass2"] <= 1, "invalid pair metric")
    with (SNAP.parent / "comparison/summary.csv").open(encoding="utf-8-sig") as f:
        archived = {(r["group"],r["arm"]): r for r in csv.DictReader(f)}
    for r in full["summary"]:
        prior = archived[r["group"], old.NEW if r["arm"] == NEW else r["arm"]]
        require(all(abs(float(prior[k])-r[k]) < 1e-12 for k in (*RANKED, "pairs", "common")),
                "benchmark or metric drift")
    for group in GROUPS:
        tied = [r for r in full["rankings"] if r["group"] == group and r["arm"] in (NEW, old.NEW)]
        require(len(tied) == 2 and all(tied[0]["rank_"+k] == tied[1]["rank_"+k] for k in RANKED),
                "unequal ranks for identical results")
    empty_actions = analyze(dict(rows=[dict(r, actions=[]) for r in data]))
    require(all(r["D"] is None and r["success_rate"] is not None for r in empty_actions["rankings"]),
            "scores must survive unavailable behavior")
    for size in (0, 1, 17):
        partial = analyze(dict(rows=data[:size]))
        require(len(partial["coverage"]) == 100 and len(partial["rankings"]) == 12,
                "partial coverage")
        if size < 2:
            require(not partial["pairs"] and all(r["rank_D"] is None for r in partial["rankings"]),
                    "spurious ranking")
    for bad in ([data[0]] * 2, [dict(data[0], observations="wrong")], [dict(data[0], repeat=99)]):
        try:
            matched(bad)
        except ValueError:
            continue
        raise AssertionError("invalid row accepted")
    print("OK: simulated six-arm comparison, incomplete and empty cohorts, drift and duplicate checks")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--fetch", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    opts = cli.parse_args()
    if opts.self_test:
        return self_test()
    if not opts.fetch and not CACHE.exists():
        cli.error("use --fetch to create the v4D2 feature cache")
    batch = fetch() if opts.fetch else json.loads(gzip.decompress(CACHE.read_bytes()))
    tables = analyze(batch)
    OUT.mkdir(exist_ok=True)
    if opts.fetch:
        if CACHE.exists():
            previous = json.loads(gzip.decompress(CACHE.read_bytes()))
            current = {(r["task"], r["repeat"]): r for r in batch["rows"]}
            require(all(current.get((x["task"], x["repeat"])) == x for x in previous["rows"])
                    and all(batch["plans"].get(k) == v for k, v in previous["plans"].items()),
                    "scores changed or disappeared, keeping previous cache")
        temp = CACHE.with_suffix(".tmp")
        temp.write_bytes(gzip.compress(json.dumps(batch,separators=(",", ":")).encode(),mtime=0))
        os.replace(temp, CACHE)
    for name, records in tables.items():
        dst = OUT / (name + ".csv")
        with dst.open("w", newline="", encoding="utf-8-sig") as f:
            if records:
                writer = csv.DictWriter(f, fieldnames=list(records[0]))
                writer.writeheader()
                writer.writerows(records)
            else:
                with (SNAP.parent / "comparison" / dst.name).open(encoding="utf-8-sig") as src:
                    csv.writer(f).writerow(next(csv.reader(src)))
    print("v4D2", str(len(batch["rows"])) + "/100", dict(Counter(r["status"] for r in tables["coverage"])))
    for group in GROUPS:
        print(group, "| pass/common | checkpoints/slots/pairs | value(rank)", *RANKED)
        for r in tables["rankings"]:
            if r["group"] == group:
                print(r["arm"], "%d/%d" % (r["passed"], r["common"]),
                      "%d/%d/%d" % (r["tasks"], r["slots"], r["pairs"]),
                      *("-" if r[k] is None else "%.4f(%d)" % (r[k],r["rank_"+k]) for k in RANKED))


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main()
