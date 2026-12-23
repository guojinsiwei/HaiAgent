"""No solver requests. Exercise public checkout, immutable review, diff, verifier."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import traceback

import adapter_swe as swe


def smoke(row):
    task = row["task"]
    audit = out / task
    audit.mkdir()
    job = dict(task=row["id"], benchmark=row["benchmark"], experiment="offline-no-model")

    def mock(spec):
        cmd = ["docker", "run", "--pull", "never", "--rm", "--read-only",
               "--tmpfs", "/tmp:rw,nosuid,nodev,size=512m,mode=1777", *spec["dockerArgs"],
               "--entrypoint", "/bin/bash", spec["image"], "-ec",
               "test -s EVO_TASK.md && test -s /opt/evo-base/index || exit 4; "
               "git rev-parse HEAD; /usr/bin/env python3 -V; echo PATH=$PATH"]
        proc = subprocess.run(cmd, capture_output=True, timeout=90)
        (audit / "smoke.log").write_bytes(proc.stdout + proc.stderr)
        proc.check_returncode()
        return True

    try:
        with tempfile.TemporaryDirectory(dir=out, prefix="checkout-") as d:
            result = swe.evaluate(row, job, audit, d, mock)
            swe.ensure(result["score"] == 0 and (audit / "model.patch").stat().st_size == 0,
                       "control should fail with an empty patch")
            if row["benchmark"] == "swepro":
                gold = audit / "gold"
                gold.mkdir()
                src, _ = swe._pro(task)
                correct = swe.grade_pro(row, gold, src / "solution/gold_patch.diff")
                swe.ensure(correct["score"] == 1, "Pro oracle did not pass")
            swe.write(audit / "verified.json", dict(row=row, result=result,
                      adapter_sha256=hashlib.sha256(Path(swe.__file__).read_bytes()).hexdigest()))
            print("verified", task, flush=True)
    except Exception:
        (audit / "error.txt").write_text(traceback.format_exc())
        print("failed", task, flush=True)
        return False
    return True


if __name__ == "__main__":
    os.umask(0o077)
    arg = argparse.ArgumentParser()
    arg.add_argument("benchmark", choices=["sweverified", "swepro"])
    arg.add_argument("name")
    arg.add_argument("tasks", nargs="*")
    args = arg.parse_args()
    if args.benchmark == "swepro":
        import adapter_pro as swe
        args.name = args.name.replace("pro-check-", "pro-v2-check-")
    out = swe.HERE / args.name
    out.mkdir()
    jobs = ([swe.one(args.benchmark, t) for t in args.tasks] if args.tasks
            else swe.catalog(args.benchmark))
    with ThreadPoolExecutor(max_workers=3) as pool:
        ok = list(pool.map(smoke, jobs))
    raise SystemExit(0 if all(ok) else 1)
