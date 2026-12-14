"""Rerun only old trials whose official verifier never got its dependency bundle."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import time

from run_pair import ROOT, CONFIG, atomic, digest, run_trial

state_path = ROOT / "state.json"
repair_path = ROOT / "repair-state.json"
config = json.loads(CONFIG.read_text())
with (ROOT / "repair-verifier-cache.lock").open("x"):
    pass


def missing_cache(row):
    error = row.get("exception") or {}
    msg = error.get("exception_message", "")
    return (row.get("reward") is None and error.get("exception_type") == "FileNotFoundError"
            and "/dependency-cache/" in msg and "/ready.json" in msg)


def key(row):
    return row["task"], row["arm"]


def name(pair):
    return "--".join(pair)


repairs = {}
results = {}
with ThreadPoolExecutor(max_workers=2) as pool:
    active = {}
    while True:
        state = json.loads(state_path.read_text())
        for row in state["finished"]:
            if missing_cache(row) and name(key(row)) not in repairs:
                repairs[name(key(row))] = {"state": "queued", "task": row["task"], "arm": row["arm"]}
        for pair, future in list(active.items()):
            if not future.done():
                continue
            del active[pair]
            try:
                result = future.result()
            except Exception as error:
                result = dict(task=pair[0], arm=pair[1], status="engineering", detail=str(error))
            results[pair] = result
            repairs[name(pair)].update(state=result["status"], result=result)
        for row in repairs.values():
            if row["state"] != "queued" or len(active) >= 2:
                continue
            task, arm = key(row)
            report = ROOT / "tasks" / task / "tests/test.sh"
            cache = Path("/mnt/data3/surf3/tb2-delta-recuris-paired36-relaycore-20261206-surf3/dependency-cache") / task
            ready = json.loads((cache / "ready.json").read_text())
            if ready["test_sha256"] != digest(report) or ready["archive_sha256"] != digest(cache / "dependencies.tar"):
                raise RuntimeError(f"Verifier cache hash mismatch for {task}")
            row["state"] = "running"
            active[(task, arm)] = pool.submit(run_trial, task, arm, config, offline=False,
                                             suffix="--verifier-cache-retry")
        atomic(repair_path, repairs)
        if state.get("done") and not active and all(r["state"] != "queued" for r in repairs.values()):
            break
        time.sleep(10)

if results:
    history = [r for r in state["finished"] if key(r) in results]
    atomic(ROOT / "original-cache-failures.json", history)
    state["finished"] = [results.get(key(r), r) for r in state["finished"]]
    atomic(state_path, state)
