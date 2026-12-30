"""Native TB2.1 and AppWorld continuations, only the Delta v4D2 plugin."""
import re
import subprocess
from pathlib import Path

from campaign import accounted
from foundation import B, gate, host, job, restart
from infra_tb import ROOT, now, read, redact, save, serial, sha
from fork_gate import require
from settings200 import ARMS, AUX, CAP, CFG, FINGERPRINT, RATES, TEMPS

SOURCE = "e5e4652b9497d4797b81881a458a586487557d0e2b5c7fb41eaf0cf0d599764e"
PROOF = "ab44cb74392ed4e8f2d29e4fe4b6dabf2724a3f6c0feaa59e7709fc6b4cacb27"
import v4d2_backend as shared
from v4d2_backend import ARM, METHOD, setup


def prepare(workers=4, api_slots=2):
    require(B == ROOT / "v4d2-tba-20261227"
            and not gate.held(), "wrong deployment or stopped")
    info = shared.stage(host, SOURCE, PROOF)
    src = read(B / "source-design.json")
    proof = read(B / "source-verified.json")
    require(src.pop("id") == sha(serial(src)) == SOURCE and proof["plan"] == SOURCE
            and proof["offline"] is True and sha(serial(proof)) == PROOF, "source lock drift")
    require(src["cfg"] == CFG and src["fingerprint"] == FINGERPRINT
            and src["temperature"] == TEMPS and TEMPS[ARM] == 1.2
            and src["auxiliary_temperature"] == AUX and src["turns"] == CAP
            and src["price_cny"] == list(RATES) and src["arms"] == list(ARMS)
            and src["v4"] == host.BASE_V4, "source configuration drift")
    require(all(info["original_files"].get(f, info["files"].get(f)) == sig
                for f, sig in src["files"].items()), "runner drift")
    pts = restart()
    require(pts == src["points"] and len(pts) == 10, "archived points changed")
    images = sorted({pt["image"] for pt in pts})
    found = subprocess.check_output(["docker", "image", "inspect", "--format", "{{.Id}}",
                                     *images], text=True, timeout=60).splitlines()
    require(sorted(found) == images, "missing pinned image")
    settings = {k: v for k, v in src.items()
                if k not in {"experiment", "methods", "jobs", "memory"}}
    settings.update(source_plan=SOURCE, source_verified=PROOF, observations=proof["observations"])
    plan = shared.initialize(settings, info, workers, api_slots)
    return plan, pts


def _start(plan, point, n, out, phase):
    out = Path(out).resolve()
    require(B in out.parents and gate._plan is plan and not gate.held()
            and plan["method"] == METHOD and point in plan["points"]
            and type(n) is int and 0 <= n < plan["repeats"]
            and dict(point=point["id"], repeat=n) in plan["jobs"], "unapproved attempt")
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    match = re.fullmatch(r"attempt-(\d+)", out.name)
    attempt = 0 if phase == "smoke" else (int(match[1]) if match else 1)
    item = job(plan, point, ARM, n, attempt, phase)
    shared.bind_job(plan, point, item, out)
    return out, item


def _check(plan, point, result):
    require(result["observations"] == plan["observations"][point["id"]]
            and result["history"] == sha(serial(point["records"])), "public history changed")


def capture(plan, point, out):
    """Capture DSH's translated first request in a fresh, unmodified offline workspace."""
    out, item = _start(plan, point, 0, out, "smoke")
    result = host.run(out, point, item, None)
    _check(plan, point, result)
    shared.verify_job(plan, point, item, out, result)
    require(result["score"] == 0, "expected failing initial state")
    return shared.offline_receipt(plan, point, out, result)


def execute(plan, point, n, out):
    """Run one independent continuation and publish a score only after native accounting."""
    out, item = _start(plan, point, n, out, "formal")
    try:
        result = host.run(out, point, item, None)
        _check(plan, point, result)
        shared.verify_job(plan, point, item, out, result)
        grade = read(out / "audit/official.json")
        require(grade["id"] == point["benchmark"] + ":" + point["task"]
                and grade["score"] == result["score"] in (0, 1)
                and grade["image_id"] == point["image"]
                and grade["initial_sha"] == point["initial_sha"], "grade mismatch")
        accounted(out, (point["id"], n, ARM), plan)
        answer = dict(score=int(result["score"]), tokens=int(result["tokens"]))
        save(out / "official.json", dict(grade, plan=plan["id"], task=point["task"],
             benchmark=point["benchmark"], point=point["id"], arm=ARM, method=plan["method"],
             repeat=n, trial=item["id"], attempt=item["attempt"], termination=result["status"], at=now(),
             tokens=answer["tokens"]))
        return answer
    except Exception as exc:
        failed = "assessment-error.json" if (out / "solved.json").exists() else "interruption.json"
        save(out / failed, dict(at=now(), plan=plan["id"], trial=item["id"],
                                error=redact(exc) or type(exc).__name__))
        raise
