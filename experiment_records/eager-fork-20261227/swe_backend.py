"""Fresh SWE-Verified continuations on the native, cache-isolated DSH snapshots."""
from pathlib import Path
import math
import re
import subprocess
import threading

from evaluator import official
from pinned import B, ROOT, require
from preflight import gate, host, job
from roll_seal import verified_grade
from settings200 import AUX, CAP, CFG, RATES, TEMPS
from wire import now, read, redact, save, serial, sha
import isolation


ARM = "high"  # Native DSH, one solver sample, no memory injection.
FP = "73542ed2c8053d571c85d712aa4ac397"
SOURCES = {
    "eager-swe0-20261227": (
        "51611968d6a9eae525ae4467d4dc62e7658a398432879da157a8e7b8e3f986a9",
        "ed892489aee62afda2641bf61d7909767cc7eb03a60b05af36b33987c6c2bbda",
        "0f8f50d6c6faf80612775bf3655b33b67b855f51fae0d4a07e24fd28f5735cad",
    ),
    "eager-swe1-20261227": (
        "2db8aa76096e670ef9364bcdcfa132de1c82184c70a25e5db2a7d7db93694d57",
        "b8698761779d7b79244dc51dd1002dae1b1d19628bd1c9158316cd4135c3c87d",
        "ac34186e5619eb6da45fbfa7cc708134d0256cbbd98f92a76436a3ab52a99d47",
    ),
}
DEP = "maintenance-2257/packages/appdirs.py"
DEP_SHA = "83df6cdac5e19ef4c49bbf688f86d62344e86a973efd298a28d5ef3971e45627"
TASK = "pylint-dev__pylint-4661"


def _grader_dependency():
    """Apply the archived 4661 correction only to that task's grading container."""
    original = official.docker
    target = "/opt/miniconda3/envs/testbed/lib/python3.9/site-packages/appdirs.py"

    def checked(args, *xs, **kwargs):
        if args[0] == "run" and args[-2:] == [TASK, "pylint-dev/pylint"]:
            require(sha((B / DEP).read_bytes()) == DEP_SHA, "grader dependency changed")
            i = args.index("--entrypoint")
            args = args[:i] + official.bind(B / DEP, target) + args[i:]
            pos = args.index(official.SCRIPT)
            args[pos] = ("set -e\n/opt/miniconda3/envs/testbed/bin/python -I -B -c "
                         "'import appdirs; assert appdirs.__version__==\"1.4.4\"'\n" + official.SCRIPT)
        return original(args, *xs, **kwargs)
    official.docker = checked


def _snapshot(point):
    d = B / "points" / point["id"]
    require(point["origin"]["score"] == point["pre_score"] == 0
            and point["origin"]["turns"] > point["cut"] + 1, "invalid failure source")
    for f, key in (("base.diff", "patch"), ("prefix.json", "prefix_hash"), ("tmp.tar", "tmp")):
        require(sha((d / f).read_bytes()) == point[key], "snapshot drift " + point["task"])
    grade = read(d / "prior.json")
    require(grade["score"] == 0 and grade["task"] == point["task"]
            and grade["tests"]["FAIL_TO_PASS"][1] > 0
            and grade["image_id"] == point["base_image"] and grade["commit"] == point["commit"]
            and grade["patch_sha256"] == point["patch"], "not a graded failure")
    return sha(serial(grade))


def prepare():
    require(B.name in SOURCES and B == Path(__file__).resolve().parent == ROOT / B.name
            and not gate.held(), "wrong deployment or stopped")
    parent, proof_hash, smoke_hash = SOURCES[B.name]
    src = read(B / "source-design.json")
    proof = read(B / "source-verified.json")
    smoke = read(B / "source-offline-check.json")
    require(src.pop("id") == sha(serial(src)) == parent == proof["plan"] == smoke["verified"]
            and sha(serial(proof)) == proof_hash and sha(serial(smoke)) == smoke_hash
            and not smoke["paid"] and proof["calls"] == 0, "unverified source")
    require(src["cfg"] == CFG == dict(group="DeepSeek official", model="deepseek-flash", account_reasoning=False)
            and src["temperature"] == TEMPS and TEMPS[ARM] == 1.3
            and src["auxiliary_temperature"] == AUX == .3 and src["price_cny"] == list(RATES)
            and src["fingerprint_reference"] == FP and src["dsh"] == "0.2.0-rc.2"
            and src["v4"] == host.V4 and src["turns"] == CAP == 200
            and (src["maxRequests"], src["maxTools"], src["seconds"], src["max_tokens"],
                 src["samples"]) == (400, 600, 7200, 16384, 1), "source configuration drift")
    files = {p.name: sha(p.read_bytes()) for p in sorted(B.iterdir())
             if p.suffix in (".py", ".mjs", ".yml")}
    for name, h in src["local_files"].items():
        if "/" not in name and name != "source.json":
            require(sha((B / name).read_bytes()) == h, "runner drift " + name)
            files[name] = h
    sources = {k: v for k, v in src["sources"].items()
               if not k.startswith("dsh-v4-rs200-official-20261223-r2/")}
    for name, h in {**sources, **src["external"]}.items():
        require(sha((ROOT / name).read_bytes()) == h, "runtime drift " + name)
    pts = src["points"]
    observations = {x["point"]: x["observations"] for x in smoke["checks"] if ARM in x["arms"]}
    require(len(pts) == len(observations) == 5 and set(observations) == {p["id"] for p in pts},
            "unverified points")
    inputs = {i + "/high": proof["inputs"][i + "/high"] for i in observations}
    prior = {p["id"]: _snapshot(p) for p in pts}
    images = sorted({p[k] for p in pts for k in ("image", "base_image")})
    found = subprocess.check_output(["docker", "image", "inspect", "--format", "{{.Id}}",
                                     *images], text=True, timeout=60).splitlines()
    require(sorted(found) == images, "missing pinned image")
    if any(p["task"] == TASK for p in pts):
        require(sha((B / DEP).read_bytes()) == DEP_SHA, "missing grader dependency")
        files[DEP] = DEP_SHA
    settings = {k: src[k] for k in ("cfg", "dsh", "points", "v4", "maxRequests", "maxTools",
                                    "max_tokens", "seconds", "samples", "cap", "batch_ceiling_cny",
                                    "auxiliary_temperature", "turns", "price_cny", "external", "temperature")}
    settings.update(experiment=B.name, method="eager-adapt", wire_arm=ARM, arms=[ARM],
                    workers=16, api_slots=16, source_plan=parent, source_verified=proof_hash,
                    source_offline=smoke_hash, fingerprint=FP, sources=sources, files=files,
                    inputs=inputs, observations=observations, zero=prior)
    plan = dict(settings, id=sha(serial(settings)))
    frozen = B / "backend-plan.json"
    if frozen.exists():
        require(read(frozen) == plan, "backend plan drift")
    else:
        save(frozen, plan)
    if gate._plan is None:
        gate.ARMS = (ARM,)
        gate._pool = threading.BoundedSemaphore(plan["api_slots"])
        host.OLD = B
        host.DESIGN = plan
        isolation.install()
        if DEP in files:
            _grader_dependency()
    gate.initialize(plan)
    gate._inputs = inputs
    return plan, pts


def _start(plan, point, n, out, phase):
    out = Path(out).resolve()
    require(B in out.parents and gate._plan is plan and not gate.held()
            and plan["method"] == "eager-adapt" and point in plan["points"]
            and type(n) is int and n >= 0, "unapproved attempt")
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    match = re.fullmatch(r"attempt-(\d+)", out.name)
    attempt = 0 if phase == "smoke" else (int(match[1]) if match else 1)
    item = job(plan, [point["id"], n, ARM], phase, attempt)
    save(out / "job.json", item)
    return out, item


def _run(plan, point, out, item):
    result = host.run(out, point, item, None, gate.gate)
    require(result["observations"] == plan["observations"][point["id"]]
            and result["history"] == point["history_hash"] and result["plan"] == plan["id"]
            and result["offline"] == (item["phase"] == "smoke")
            and (result["point"], result["repeat"], result["arm"]) == (point["id"], item["repeat"], ARM)
            and result["patch_sha"] == sha((out / "workspace.diff").read_bytes()), "continuation drift")
    check = read(out / "audit/isolation.json")
    require(check["solver"]["cache_empty"] and check["solver"]["readonly"]
            and check.get("reviewer", check["solver"]) == check["solver"], "cache isolation")
    return result


def capture(plan, point, out):
    """Capture the native first public DSH request with only a local mock response."""
    out, item = _start(plan, point, 0, out, "smoke")
    result = _run(plan, point, out, item)
    msg = gate.validation_inputs[point["task"], ARM]
    tag = point["id"] + "/" + ARM
    digest = sha(serial(msg))
    require(not (out / "physical.jsonl").exists() and read(out / "meter.json")["physical"] == 0
            and result["patch_sha"] == point["patch"] and digest == plan["inputs"][tag],
            "offline input drift")
    save(out / "check.json", dict(plan=plan["id"], input=digest, tag=tag, at=now(),
                                 seen=result["observations"], offline=True))
    return msg


def _accounted(plan, point, out, item):
    first = host.lines(out / "audit/initial-message.jsonl")
    require(len(first) == 1 and first[0]["sha"] == plan["inputs"][point["id"] + "/high"],
            "first request drift")
    meter = read(out / "meter.json")
    rows = host.lines(out / "physical.jsonl")
    ends = [r for r in rows if r["event"] != "start"]
    starts = [r["uid"] for r in rows if r["event"] == "start"]
    require(not meter["failed"] and not meter["offline"] and 0 < len(ends) == meter["physical"] <= 400
            and len(set(r["uid"] for r in ends)) == len(ends)
            and starts == [r["uid"] for r in ends if r["posted"]], "unsettled request")
    for i, r in enumerate(ends, 1):
        expected = TEMPS[ARM] if r["role"] in gate.SOLVER else AUX
        require(r["plan"] == plan["id"] and r["trial"] == item["id"] and r["arm"] == ARM
                and r["task"] == point["task"] and r["physical"] == i
                and r["temperature"] == expected and r["thinking"] == "disabled"
                and not r.get("unknown"), "request attribution drift")
        if r["posted"]:
            require(r["http"] == 200 and r["done"] and r["tokens"] > 0
                    and r["returned"] == r["requested"] == CFG["model"] and r["fingerprint"] == FP,
                    "provider or metering drift")
    require(sum(r.get("tokens", 0) for r in ends) == meter["tokens"] > 0
            and math.isclose(math.fsum(r["charge"] for r in ends), meter["spent"]),
            "usage mismatch")
    return meter


def execute(plan, point, n, out):
    out, item = _start(plan, point, n, out, "formal")
    try:
        record = _run(plan, point, out, item)
        meter = _accounted(plan, point, out, item)
        patch = (out / "workspace.diff").read_bytes().decode()
        g = verified_grade(host.ITEMS[point["task"]], patch, out / "grades")
        require(g["task"] == point["task"] and g["status"] == "graded"
                and g["image_id"] == point["base_image"] and g["commit"] == point["commit"]
                and g["patch_sha256"] == record["patch_sha"] and g["score"] in (0, 1), "grade drift")
        g.update(plan=plan["id"], task=point["task"], benchmark="SWE-Verified", point=point["id"],
                 arm=ARM, method=plan["method"], repeat=n, trial=item["id"], termination=record["status"],
                 tokens=meter["tokens"], at=now())
        if point["task"] == TASK:
            g["dependency_sha256"] = DEP_SHA
        save(out / "official.json", g)
        return dict(score=g["score"], tokens=meter["tokens"])
    except Exception as exc:
        path = "assessment-error.json" if (out / "solved.json").exists() else "interruption.json"
        save(out / path, dict(at=now(), plan=plan["id"], trial=item["id"],
                              error=redact(exc) or type(exc).__name__))
        raise
