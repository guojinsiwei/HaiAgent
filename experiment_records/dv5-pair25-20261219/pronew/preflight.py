"""Start each original no-op and oracle control as its image arrives, then publish vetted rows."""
from concurrent.futures import ThreadPoolExecutor
import fcntl
import os
import subprocess
import sys
import time

from .adapter import HERE, base, catalog, ensure


def inspect_image(task):
    proc = subprocess.run(["docker", "image", "inspect", "--format", "{{.Id}}",
                           base.PRO_IMAGE + task], capture_output=True, text=True, timeout=30)
    return proc.stdout.strip() if proc.returncode == 0 else None


def smoke(task):
    prefix = task.split("-")[1][:7]
    name = "pro-v2-check-" + prefix
    target = HERE / name / task
    if not (target / "verified.json").exists():
        with (HERE / (name + ".log")).open("xb") as log:
            subprocess.run([sys.executable, "-B", str(HERE / "smoke_swe.py"), "swepro",
                            name, task], stdout=log, stderr=log, timeout=7200, check=True)
    row = base.one("swepro", task)
    evidence = base.read(target / "verified.json")
    ensure(evidence["row"] == row and evidence["adapter_sha256"] == base.sha(HERE / "adapter_pro.py")
           and evidence["result"]["score"] == 0 and evidence["result"]["id"] == row["id"]
           and (target / "model.patch").stat().st_size == 0,
           "bad control or image drift")
    control = {}
    for name, expected in (("swe-grade", 0), ("gold", 1)):
        official = base.read(target / name / "official.json")
        verifier = target / name / "verifier"
        ensure(official["image"] == row["image_id"] and official["id"] == task
               and official["score"] == expected and official["tests"] > 0
               and official["report"] == base.sha(verifier / "output.json")
               and (verifier / "reward.txt").read_text().strip() == str(expected),
               "control failed " + task)
        control[name] = official
    print("checked", prefix, control["swe-grade"]["tests"], control["gold"]["tests"], flush=True)
    return row, control


def run():
    tasks = list(base.read(HERE / "pro-files.json"))
    pending = list(tasks)
    futures = {}
    end = time.monotonic() + 2700
    with ThreadPoolExecutor(2) as pool:
        while pending:
            for task in list(pending):
                if inspect_image(task):
                    pending.remove(task)
                    futures[task] = pool.submit(smoke, task)
                    print("ready", task, flush=True)
            if pending:
                ensure(time.monotonic() < end, "waiting on " + str(pending))
                time.sleep(10)
        results = [futures[t].result() for t in tasks]
    rows = catalog("swepro")
    ensure([row for row, _ in results] == rows, "catalog drift")
    for filename, data in (("controls.json", [c for _, c in results]), ("rows.json", rows)):
        path = HERE / filename
        if not path.exists():
            base.write(path, data)
        ensure(base.read(path) == data, "published data changed")
    print(len(rows), "verified", flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    with (HERE / "controls.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run()
