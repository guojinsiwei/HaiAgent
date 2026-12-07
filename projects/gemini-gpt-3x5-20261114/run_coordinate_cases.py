"""Run each evidenced Gemini case once, preserving the original attempt and meter."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import nullcontext
import fcntl
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import threading
import time


ROOT = Path(__file__).resolve().parent
HERE = ROOT/"maintenance-20261115"
SCHOOL = socket.gethostname().upper() == "WZ7"
BENCH = (ROOT.parent if SCHOOL else Path("/mnt/data3/surf3/osworld-migration-20261112/vab-shard-20261114/school-root"))/"vab-webarena-lite-20261112"
PYTHON = BENCH/".venv/bin/python"


def run(row, limits):
    benchmark, method, task = (row[k] for k in ("benchmark","method","task"))
    key = ["gemini",benchmark,method,task]
    assigned = json.loads((ROOT/("wz7.json" if SCHOOL else "surf3.json")).read_text())["tasks"]
    if key not in assigned or benchmark not in ("vab","webgames"):
        raise ValueError("Case outside the assigned browser shard")
    suffix = Path("gemini")/benchmark/method/task.replace("/*","-all")
    original = ROOT/"runs"/suffix/"result.json"
    assert hashlib.sha256(original.read_bytes()).hexdigest() == row["result_sha256"]
    result = json.loads(original.read_text())
    assert result.get("official_score", result.get("score")) == 0
    site = result.get("site",benchmark)
    if benchmark == "vab":
        tasks = json.loads((BENCH/"runtime/config_files/wa/test_webarena_lite.raw.json").read_text())
        native = next(v for v in tasks if int(v["task_id"]) == int(task))
        assert native["sites"] == [site] and not native.get("require_reset")
        assert "fuzzy_match" not in json.dumps(native["eval"])
    target = ROOT/"coordinates-001"/suffix
    with limits[site]:
        if target.exists() or (ROOT/"STOP").exists():
            return
        env = dict(os.environ, GEMINI_VAB_ATTEMPT="coordinates-001")
        if SCHOOL:
            from wz_native_fill import attached
            for attempt in range(4):
                try:
                    connection = attached(key)
                    break
                except (OSError, ValueError, RuntimeError):
                    if attempt == 3:
                        raise
                    time.sleep(10)
        else:
            connection = nullcontext(None)
        script = "vab.py" if benchmark == "vab" else ("wz_web.py" if SCHOOL else "webgames.py")
        args = [PYTHON,"-Bu",ROOT/script]
        if not SCHOOL and benchmark == "webgames":
            args.append("worker")
        logdir = HERE/"coordinate-worker-logs"
        logdir.mkdir(exist_ok=True)
        with connection as wire, (logdir/("-".join(key)+".log")).open("ab") as log:
            subprocess.run([*args,"gemini",method,task],cwd=ROOT,env=env,
                           stdin=wire if SCHOOL else subprocess.DEVNULL,
                           stdout=wire if SCHOOL else log,stderr=log,check=True)
        if not (target/"result.json").is_file():
            raise RuntimeError("Worker exited without a terminal result")


def main():
    rows = json.loads((HERE/"coordinate-cases-matched.json").read_text())
    caps = {"webgames":7, "map":1, "shopping_admin":1, "reddit":1}
    if not SCHOOL:
        proof = Path("/mnt/data3/surf3/osworld-migration-20261112/vab-shard-20261114/original-site-expansion-20261114/LIVE-STATUS.json")
        for site in ("gitlab","shopping"):
            caps[site] = min(11, int(json.loads(proof.read_text())["site"][site]["peak"]))
    limits = {site:threading.Semaphore(cap) for site,cap in caps.items()}
    with (HERE/"coordinate-batch.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with ThreadPoolExecutor(max_workers=7 if SCHOOL else 16) as pool:
            jobs = {pool.submit(run,row,limits):row for row in rows}
            for done in as_completed(jobs):
                row = jobs[done]
                try:
                    done.result()
                except Exception as error:
                    print(row["benchmark"],row["method"],row["task"],type(error).__name__,str(error)[:160],flush=True)


if __name__ == "__main__":
    main()
