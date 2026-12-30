"""Offline staging for Delta v4D2 on example-host. No experiment imports or API calls.

Place delta-v4d2-rc1.json and allowlist.json next to this script in the controller.
An optional digest argument adds an explicit check against the release manifest.
Only a freshly created sibling directory is writable, never the old runs.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import sys


ROOT = Path("/EXAMPLE_WORKSPACE/motivation-classics-20261220")
CTRL = ROOT / "v4d2-controller-20261227"
BASE = "d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea"
PREVIOUS = "7a6bb7b30210f976fd4a775a1048133594f95551e1b1bfd68de3163fd636afa8"
MANIFEST = "delta-v4d2-rc1.json"
ALLOW = "d139d62af73b6bf3c24faadeb0ead1341cb5ce116fe1525b27ee8a90825c3f0a"
COUNTS = {"swe0": 25, "swe1": 25, "tba": 50}
OLD_PLANS = {
    "swe0": "a72c746a966944e73ce148e79603fca0299805dd5ef360123fc55978ada4991f",
    "swe1": "72b07d3383de0be08156baa92ff3f96e368d2d3db00bb93a4de262c5447a6b37",
    "tba": "898e67715397e13bd2050e8f0560853cdb82d9a50037b732207de4cd9214dce1"
}
# Only these three reference slots were accepted on the second attempt.
REPAIRED = {
    ('04f845c602a56c66f5ae7eb2a77857920508f0cda24777b8af68403e6cea65a8', 4),
    ('3e3aa040a9c294637eaffb7ddfc4b4c9f82fea7267117e47a1d038d3e1735aee', 4),
    ('beec04b166a8ab0d', 3),
}
PARENTS = {
    "swe0": "fe9413a789ab546ddfb7bf994a442df5fa2e277e6a0897a8956dc89759969dfe",
    "swe1": "a04b478eb5c73024e2675505b297f98c97945aa7f5928b6a6fde77f7c22e043e",
    "tba": "fe3c3073dd9731d40afa8db679311f94963beb0d5260b837c660e2f4cf64a90f",
}
APPDIRS = "maintenance-2257/packages/appdirs.py"
APPDIRS_SHA = "83df6cdac5e19ef4c49bbf688f86d62344e86a973efd298a28d5ef3971e45627"
FEEDBACK = "maintenance/decision_feedback.py"


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def serial(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode()


def load(path, expected=None):
    require(path.is_file() and path.resolve() == path, f"missing or linked file {path}")
    data = path.read_bytes()
    require(expected is None or sha(data) == expected, f"file drift {path}")
    return data


def check_plan(plan, expected):
    require(plan["id"] == expected == sha(serial({k: v for k, v in plan.items() if k != "id"})),
            "plan identity mismatch")


def allowlist():
    """Only identifiers and repetition numbers leave the local reference data."""
    jobs = json.loads(load(CTRL / "allowlist.json", ALLOW))
    require(len(jobs) == 100 and all(
        set(j) == {"point", "repeat"} and re.fullmatch(r"[0-9a-f]{16}|[0-9a-f]{64}", j["point"])
        and type(j["repeat"]) is int and 0 <= j["repeat"] < 10 for j in jobs),
        "invalid allowlist schema")
    keys = {(j["point"], j["repeat"]) for j in jobs}
    require(len(keys) == 100 and len({p for p, _ in keys}) == 20, "incomplete or repeated slots")
    return keys


def roster(shard, points):
    """Preserve legacy round-robin order and original repeat numbers, including gaps."""
    allowed = allowlist()
    keys = [p["id"] for p in points]
    width = 5 if shard == "tba" else 10
    jobs = [dict(point=k, repeat=n) for n in range(width) for k in keys if (k, n) in allowed]
    require(len(set(keys)) == len(keys) and len(jobs) == COUNTS[shard]
            and all((k, 0) in allowed for k in keys)
            and {(j["point"], j["repeat"]) for j in jobs} == {(k, n) for k, n in allowed if k in keys},
            "unmatched slots in " + shard)
    return jobs


def reference_trial(shard, point, n, cfg):
    """Verify the historical job and plugin seed without reading its outcome."""
    pid, arm = point["id"], "delta_v4"
    require((pid, n) in allowlist(), "unapproved reference key")
    attempt = 2 if (pid, n) in REPAIRED else 1
    root = ROOT / f"v4d-{shard}-20261227" / "runs" / pid / str(n) / arm / f"attempt-{attempt:02d}"
    old = json.loads(load(root / "job.json"))
    actual = json.loads(load(root / "audit/device/identity.json"))
    plan = OLD_PLANS[shard]
    attrs = dict(task=point["task"], point=pid, arm=arm, source=PREVIOUS, experiment=plan)
    require(all(actual[k] == v for k, v in attrs.items()), "reference identity mismatch")
    item = dict(attrs, repeat=n, attempt=attempt, phase="formal", cfg=cfg)
    if shard == "tba":
        item.update(benchmark=point["benchmark"], workspace="/app", wall=7200)
        expected = sha(serial(item))
    else:
        item.update(benchmark="sweverified", workspace="/testbed")
        expected = sha(serial([plan, "formal", [pid, n, arm], attempt]))
    require(old["id"] == expected and all(old[k] == v for k, v in item.items())
            and actual["config"]["routeDiversity"] is True
            and actual["config"]["branchSeed"] == sha(expected.encode()),
            "wrong v4D reference trial or branch seed")
    return expected


def seed_lock(shard, points, jobs, cfg):
    by_id = {p["id"]: p for p in points}
    trials = [reference_trial(shard, by_id[j["point"]], j["repeat"], cfg) for j in jobs]
    require(len(set(trials)) == len(jobs) == COUNTS[shard], "reference collision")
    return sha(serial(trials))


def fingerprint(expected):
    manifest = json.loads(load(CTRL / MANIFEST))
    require(manifest["source"] == expected and expected not in (BASE, PREVIOUS), "wrong release")
    directory = CTRL / "src"
    files = {}
    for p in sorted(directory.iterdir()):
        require(re.fullmatch(r"[a-zA-Z0-9_.-]+\.mjs", p.name), f"unexpected plugin file {p}")
        files[p.name] = sha(load(p))
    locked = {k[4:]: v for k, v in manifest["files"].items() if k.startswith("src/") and k.endswith(".mjs")}
    require("plugin.mjs" in files and sha(serial(files)) == expected and files == locked, "wrong v4D2 release")
    return files


def replace(text, old, new):
    require(text.count(old) == 1, f"unexpected runner source around {old!r}")
    return text.replace(old, new)


def derive_host(raw, digest, count):
    # Preserve both legacy asset checks against BASE_V4, including the original
    # EAD deployment and the old native file inventory. Bind only the new plugin.
    s = replace(raw.decode(), f'V4 = "{BASE}"',
                f'BASE_V4 = "{BASE}"\nV4 = "{digest}"\n'
                'V4D2_SRC = ROOT / "v4d2-controller-20261227" / "src"')
    s = replace(s, 'p["v4"] == V4', 'p["v4"] == BASE_V4')
    s = replace(s, 'sha(serial(files)) == V4, "Delta v4 drift")',
                'sha(serial(files)) == BASE_V4, "Delta v4 drift")\n'
                '    release = {f.name:sha(f.read_bytes()) for f in V4D2_SRC.iterdir()\n'
                '               if f.suffix == ".mjs" and f.is_file() and f.resolve() == f}\n'
                f'    require(len(release) == {count} == len(list(V4D2_SRC.iterdir())) and\n'
                '            sha(serial(release)) == V4, "Delta v4D2 release drift")')
    s = replace(s, '(V/"native","/opt/delta2_evo/src")', '(V4D2_SRC,"/opt/delta2_evo/src")')
    s, matches = re.subn(r"(?m)^def run\(d,point,job,[^\n]+\):$",
                         lambda m: m[0] + '\n    require(job["arm"] == "delta_v4", "v4D2 only")', s)
    require(matches == 1, "missing continuation entry point")
    compile(s, "host.py", "exec")
    return s.encode()


def derive_worker(raw, digest, count):
    s = replace(raw.decode(), f"const DELTA='{BASE}';", f"const DELTA='{digest}';")
    s = replace(s, "Object.keys(files).length!==45", f"Object.keys(files).length!=={count}")
    s = replace(s, "if(!variants.includes(arm)||",
                "if(arm!=='delta_v4'||!variants.includes(arm)||")
    s = replace(s, "await ctx.plugin(withReviewer(plugin),config);",
                """if(typeof job.id!=='string'||!job.id)throw Error('missing v4D2 branch id');
    if(typeof job.referenceJob!=='string'||!/^[a-f0-9]{64}$/u.test(job.referenceJob)||
       job.referenceJob===job.id)throw Error('invalid v4D reference id');
    const verifiedStart={observationHash:sha(transcript),transcript,route};
    Object.assign(config,{routeDiversity:true,branchSeed:sha(job.referenceJob)});
    await ctx.plugin(withReviewer(plugin),{...config,verifiedStart});""")
    require(s.count("Object.assign(identity,{source,config});") == 1 and
            "const route={provider,model,maxTokens}" in s, "identity or route changed")
    return s.encode()


def materialize(shard, sources):
    old = ROOT / f"eager-{shard}-20261227"
    target = ROOT / f"v4d2-{shard}-20261227"
    parent = json.loads(load(old / "backend-plan.json"))
    check_plan(parent, PARENTS[shard])
    payload = {f: load(old / f) for f in ("source-design.json", "source-verified.json")}
    design = json.loads(payload["source-design.json"])
    proof = json.loads(payload["source-verified.json"])
    check_plan(design, parent["source_plan"])
    require(proof["plan"] == design["id"] and sha(serial(proof)) == parent["source_verified"]
            and design["v4"] == parent["v4"] == BASE and design["points"] == parent["points"]
            and len(design["points"]) == (10 if shard == "tba" else 5)
            and design["temperature"]["delta_v4"] == 1.2, "wrong historical design")
    for name, digest in parent["files"].items():
        if name in ("swe_backend.py", "tba_backend.py"):
            continue
        require(name in (APPDIRS,"packages.json") or re.fullmatch(r"[a-zA-Z0-9_.-]+\.(py|mjs|yml)", name),
                f"unexpected runner file {name}")
        payload[name] = load(old / name, digest)
    if shard != "tba":
        f = "source-offline-check.json"
        payload[f] = load(old / f)
        smoke = json.loads(payload[f])
        require(sha(serial(smoke)) == parent["source_offline"] and smoke["verified"] == design["id"]
                and not smoke["paid"] and proof["calls"] == 0, "invalid offline evidence")
        # EAGer had no planner-side decision feedback and some exports contain
        # only top-level runners. The signed R2 release still pins this module.
        feedback = old / FEEDBACK
        if not feedback.exists():
            origin = "high13" if shard == "swe0" else "extra5"
            feedback = ROOT / f"swe-verified-r2-{origin}-20261224" / FEEDBACK
        payload[FEEDBACK] = load(feedback, design["local_files"][FEEDBACK])
        if shard == "swe1":
            require(sha(payload[APPDIRS]) == APPDIRS_SHA, "missing 4661 grading dependency")
        for point in design["points"]:
            key = point["id"]
            require(re.fullmatch("[0-9a-f]{16}", key) and
                    point["pre_score"] == point["origin"]["score"] == 0, "invalid SWE point")
            prefix = f"points/{key}/"
            for name, field in (("tmp.tar", "tmp"), ("prefix.json", "prefix_hash"),
                                ("base.diff", "patch")):
                payload[prefix + name] = load(old / prefix / name, point[field])
            payload[prefix + "prior.json"] = load(old / prefix / "prior.json")
            prior = json.loads(payload[prefix + "prior.json"])
            require(sha(serial(prior)) == parent["zero"][key] and prior["score"] == 0
                    and prior["task"] == point["task"] and prior["tests"]["FAIL_TO_PASS"][1] > 0
                    and prior["patch_sha256"] == point["patch"], "unverified SWE starting state")
    else:
        require(proof["offline"] and all(p["source"]["score"] == 0 for p in design["points"]),
                "unverified TB/App starting state")
    release = sha(serial(sources))
    originals = {f: sha(payload[f]) for f in ("host.py", "worker.mjs")}
    payload["host.py"] = derive_host(payload["host.py"], release, len(sources))
    payload["worker.mjs"] = derive_worker(payload["worker.mjs"], release, len(sources))
    jobs = roster(shard, design["points"])
    meta = dict(experiment=target.name, method="delta_v4d2", wire_arm="delta_v4",
                manifest=sha(load(CTRL / MANIFEST)), allowlist=ALLOW, jobs=jobs,
                reference_plan=OLD_PLANS[shard],
                seed_lock=seed_lock(shard, design["points"], jobs, design["cfg"]),
                base_v4=BASE, v4=release, src=sources, source_plan=design["id"],
                source_verified=parent["source_verified"], source_offline=parent.get("source_offline"),
                eager_plan=parent["id"], original_files=originals,
                files={f: sha(data) for f, data in payload.items()})
    meta["id"] = sha(serial(meta))
    payload["stage.json"] = serial(meta)
    return target, payload, meta["id"]


def publish(target, payload):
    # Publish stage.json last. Never replace files or reuse partially staged runs.
    if target.exists():
        require(target.resolve() == target and (target / "stage.json").is_file(), "unsealed target")
        for name, data in payload.items():
            load(target / name, sha(data))
        return
    target.mkdir(mode=0o700)
    for name, data in payload.items():
        path = target / name
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(path.resolve() == path, "linked destination")
        with path.open("xb") as f:
            f.write(data)
        load(path, sha(data))


def main():
    os.umask(0o077)
    require(Path(__file__).resolve().parent == CTRL == CTRL.resolve() and len(sys.argv) <= 2,
            "wrong controller or arguments")
    expected = (sys.argv[1] if len(sys.argv) == 2 else
                json.loads(load(CTRL / MANIFEST))["source"])
    sources = fingerprint(expected)
    print("v4D2", expected, len(sources), flush=True)
    seen = set()
    for shard in PARENTS:
        target, payload, digest = materialize(shard, sources)
        jobs = json.loads(payload["stage.json"])["jobs"]
        seen.update((j["point"], j["repeat"]) for j in jobs)
        publish(target, payload)
        print(target.name, digest, len(jobs), "allowed jobs", flush=True)
    require(seen == allowlist(), "shards do not cover the exact resample")


if __name__ == "__main__":
    main()
