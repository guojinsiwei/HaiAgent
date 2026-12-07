from pathlib import Path
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import time

from storage_guard import capacity, healthy, save

ROOT = Path(__file__).resolve().parent
lock = (ROOT / "dispatch.lock").open("a")
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
ready = json.loads((ROOT / "ready.json").read_text())
assert len(ready["tasks"]) == 6 and ready["concurrency"] == 5 and ready["max_requests"] == 400
for name, digest in ready["deployment_sha256"].items():
    assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, name
key = json.load(sys.stdin)["key"]
pending = list(ready["tasks"])
running = {}
assert not list((ROOT / "state").glob("*.started")), "never replay an admitted attempt"

while pending or running:
    for task, process in list(running.items()):
        if process.poll() is not None:
            state = ROOT / "state" / f"{task}.json"
            if not state.exists() or json.loads(state.read_text()).get("phase") != "finished":
                save(state, {"task": task, "phase": "finished", "engineering_failure": "worker exited without terminal receipt; no retry"})
            del running[task]
    disk = {str(path): capacity(path) for path in [ROOT, Path("/mnt/data4/docker/lib")]}
    if not (ROOT / "USER-STOP").exists() and all(healthy(value) for value in disk.values()):
        while pending and len(running) < ready["concurrency"]:
            spec = pending.pop(0)
            task = spec["task"]
            env = dict(os.environ, THLD_BENCH_ROOT=spec["base"], PATH=str(ROOT / "tools") + ":" + os.environ["PATH"])
            with (ROOT / "logs" / f"{task}.log").open("x") as log:
                process = subprocess.Popen([str(ROOT / "venv/bin/python"), str(ROOT / "worker.py"), task], cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=log, stderr=log)
                process.stdin.write(json.dumps({"key": key}).encode())
                process.stdin.close()
            running[task] = process
    save(ROOT / "progress.json", {"time": time.time(), "active": list(running), "pending": [spec["task"] for spec in pending], "max_requests": 400, "concurrency": 5, "disk": disk})
    if pending or running:
        time.sleep(3)
save(ROOT / "finished.json", {"time": time.time(), "records": [json.loads(path.read_text()) for path in (ROOT / "state").glob("*.json")]})
