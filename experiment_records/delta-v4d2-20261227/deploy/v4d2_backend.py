"""Common checks for the single Delta v4D2 arm. One deployment per process."""
from pathlib import Path
import threading
import initial_proof
import limit200
import fork_gate as gate
from fork_gate import B, ROOT, read, require, save, serial, sha
from prepare import ALLOW, BASE, CTRL, PARENTS, check_plan, fingerprint, materialize, roster, reference_trial


ARM = "delta_v4"
METHOD = "delta_v4d2"
_context = threading.local()
_session = None


def stage(host, parent, verified, offline=None):
    require(Path(__file__).resolve().parent == CTRL and Path(host.__file__).resolve().parent == B
            and B == ROOT / B.name and not gate.held(), "deployment or hold")
    info = read(B / "stage.json")
    check_plan(info, info["id"])
    shard = B.name.split("-")[1]
    require(info["experiment"] == B.name and info["method"] == METHOD and info["wire_arm"] == ARM
            and info["base_v4"] == host.BASE_V4 == BASE and info["v4"] == host.V4
            and info["source_plan"] == parent and info["source_verified"] == verified
            and info["source_offline"] == offline and info["eager_plan"] == PARENTS[shard],
            "wrong deployment provenance")
    # Rebuild the expected manifest in memory from locked parents, then check
    # actual staged bytes. No writable files from any parent run are reused.
    target, _, digest = materialize(shard, fingerprint(host.V4))
    require(target == B and digest == info["id"], "derived release differs from staged release")
    for name, signature in info["files"].items():
        file = B / name
        require(file.resolve() == file and sha(file.read_bytes()) == signature, "stage drift " + name)
    return info


def initialize(settings, info, workers, api_slots):
    shard = B.name.split("-")[1]
    require(type(workers) is int and type(api_slots) is int and
            (workers, api_slots) == ((4, 2) if shard == "tba" else (2, 1)),
            "invalid scheduler allocation")
    require(info["allowlist"] == ALLOW and info["jobs"] == roster(shard, settings["points"]),
            "unapproved identifier set")
    settings.update(experiment=B.name, method=METHOD, arms=[ARM], wire_arm=ARM,
                    allowlist=ALLOW, jobs=info["jobs"], manifest=info["manifest"],
                    reference_plan=info["reference_plan"], seed_lock=info["seed_lock"],
                    workers=workers, api_slots=api_slots, v4=info["v4"], base_v4=BASE,
                    stage=info["id"], files={**info["files"], "stage.json": sha((B / "stage.json").read_bytes())})
    plan = dict(settings, id=sha(serial(settings)))
    path = B / "backend-plan.json"
    if path.exists():
        require(read(path) == plan, "backend plan drift")
    else:
        save(path, plan)
    gate.ARMS = (ARM,)
    gate._pool = threading.BoundedSemaphore(api_slots)
    gate.initialize(plan)
    return plan


def setup(plan, offline, proof):
    global _session
    require(_session is None and gate._plan is plan and not gate.held() and type(offline) is bool
            and isinstance(proof, dict) and (not proof if offline else bool(proof.get("first"))),
            "offline verification and formal runs require separate processes")
    if B.name == "v4d2-tba-20261227":
        import decision_feedback as feedback
    else:
        from maintenance import decision_feedback as feedback
    limit200.install()
    initial_proof.install(B, gate, offline, proof)
    feedback.install()
    _session = (plan, offline, proof)


def bind_job(plan, point, job, out):
    require(_session is not None and _session[0] is plan and _session[1] == (job["phase"] == "smoke")
            and job["arm"] == ARM and job["experiment"] == plan["id"] and job["point"] == point["id"]
            and job["task"] == point["task"] and plan["allowlist"] == ALLOW
            and dict(point=job["point"], repeat=job["repeat"]) in plan["jobs"], "unverified job")
    job["referenceJob"] = reference_trial(B.name.split("-")[1], point, job["repeat"], plan["cfg"])
    require(job["referenceJob"] != job["id"], "job identity reuse")
    _context.active = (job["id"], out, _session[2])
    save(out / "job.json", job)


def verify_job(plan, point, job, out, result):
    trial, folder, proof = _context.active
    require(trial == job["id"] and folder == out and result["observations"] == plan["observations"][point["id"]],
            "crossed attempts or public history drift")
    identity = read(out / "audit/device/identity.json")
    config = identity["config"]
    require(identity["experiment"] == plan["id"] and identity["arm"] == ARM
            and identity["source"] == plan["v4"] and identity["memory"] is None
            and identity["dsh"] == "0.2.0-rc.2" and identity["samples"] == 1
            and identity["solverTemperature"] == 1.2 and identity["observations"] == result["observations"]
            and "verifiedStart" not in config and config["branchSeed"] == sha(job["referenceJob"].encode())
            and all(config[k] is True for k in ("semanticPlannerEnabled", "criticEnabled", "monitorEnabled",
                                                "explorationEnabled", "routeDiversity")), "v4D2 plugin drift")
    if job["phase"] == "formal":
        initial_proof.accounted(job, out, proof)


def offline_receipt(plan, point, out, result):
    meter = read(out / "meter.json")
    require(not (out / "physical.jsonl").exists() and meter["physical"] == 0 and meter["offline"]
            and not meter["failed"] and result["tools"] >= 1, "invalid offline check")
    receipt = dict(task=point["task"], point=point["id"], observations=result["observations"],
                   history=result["history"], offline=True)
    save(out / "check.json", dict(receipt, plan=plan["id"]))
    return receipt
