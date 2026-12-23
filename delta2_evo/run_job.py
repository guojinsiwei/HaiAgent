"""Single dispatch on the trusted Linux host. Failed trials stay separate."""
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from uuid import uuid4

from .datasets.build import ROOT, digest
from .datasets.host import evaluate


def run_study(study, launch_solver, *, workers=1, manifest=ROOT / "pilot.json", **assets):
    """Advance only at cohort boundaries. Stop on a failed batch without retrying any task."""
    study = Path(study).resolve()
    study.mkdir(parents=True, exist_ok=True)
    lock = study / "coordinator-active"
    lock.mkdir()
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            while True:
                subprocess.run(["node", str(ROOT.parent / "evolution" / "cli.mjs"),
                                str(manifest), str(study)], check=True)
                jobs = json.loads((study / "pending.json").read_bytes())
                if not jobs:
                    return json.loads((study / "report.json").read_bytes())
                pending = iter(jobs)
                active = set()
                failures = []

                def dispatch():
                    job = next(pending, None)
                    if job:
                        active.add(pool.submit(run_job, study, job["id"], launch_solver,
                                               manifest=manifest, **assets))

                for _ in range(min(len(jobs), workers)):
                    dispatch()
                while active:
                    future = next(as_completed(active))
                    active.remove(future)
                    try:
                        future.result()
                    except Exception as exc:
                        failures.append(exc)
                    if not failures:
                        dispatch()
                if failures:
                    raise RuntimeError("Cohort incomplete, inspect attempt receipts before resuming") from failures[0]
    finally:
        lock.rmdir()


def run_job(study, job_id, launch_solver, *, manifest=ROOT / "pilot.json",
            app_data=None, app_image=None, gym_parquet=None):
    """launch_solver must provide the isolated DSH process, quota and wall clock."""
    study = Path(study).resolve()
    entry, = [j for j in json.loads((study / "pending.json").read_bytes()) if j["id"] == job_id]
    if job_id != digest([entry["experiment"], entry["task"], entry["arm"]]):
        raise ValueError("invalid trial ID")
    policy = study / "policies" / (entry["policyId"] + ".json")
    if digest(entry["policy"]) != entry["policyId"] or json.loads(policy.read_bytes()) != entry["policy"]:
        raise ValueError("policy changed")
    output = study / "results" / job_id
    attempts = study / "attempts" / job_id
    attempts.mkdir(parents=True, exist_ok=True)
    claim = attempts / "in-flight"
    claim.mkdir()
    try:
        if output.exists():
            raise FileExistsError("result already recorded")
        work = attempts / uuid4().hex
        audit = work / "audit"
        audit.mkdir(parents=True)
        (work / "job.json").write_text(json.dumps(entry), encoding="utf8")

        def solve(spec):
            # Only the runner gets these paths. Never expose the study root,
            # benchmark tests or credentials to the task shell.
            return launch_solver(job=entry, spec=spec, directory=audit, evo_policy=policy)

        check = ["node", str(ROOT.parent / "evolution" / "check.mjs"), str(study), str(work)]
        subprocess.run([*check, "--preflight"], check=True)
        environment = evaluate(entry, audit, work / "scratch", solve, manifest=manifest,
                               app_data=app_data, app_image=app_image, gym_parquet=gym_parquet)
        (audit / "run.json").write_text(json.dumps(dict(id=job_id, engineeringClean=True,
                                                       environment=environment)), encoding="utf8")
        subprocess.run(check, check=True)
        os.rename(audit, output)
        return output
    finally:
        claim.rmdir()
