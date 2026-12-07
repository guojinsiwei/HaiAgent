#!/usr/bin/env python3
"""Keep the paired-run repair supervisor alive without touching experiment data."""

from __future__ import annotations

import json
import fcntl
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()
REPAIR = ROOT / "repair.py"
STATUS = ROOT / "repair-status.json"
HEALTH = ROOT.parent / ROOT.name.replace("-repair1", "") / "health.json"
LOG = ROOT / "maintenance-watch.log"


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def log(message: str) -> None:
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {message}\n")


def supervisor_alive() -> bool:
    with (ROOT / "repair-orchestrator.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def start_supervisor() -> None:
    output = (ROOT / "repair-orchestrator.log").open("a", encoding="utf-8")
    subprocess.Popen(
        ["/usr/bin/python3", "-u", str(REPAIR), "supervise"],
        cwd=ROOT,
        stdin=subprocess.DEVNULL,
        stdout=output,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    output.close()
    log("restarted repair supervisor")


def main() -> None:
    log("maintenance watch started")
    while True:
        repair = read_json(STATUS)
        original = read_json(HEALTH)
        repair_state = repair.get("state")
        if repair_state == "replacements_launched":
            repair_health = read_json(ROOT / "health.json")
            if repair_health.get("state") == "finished" and not repair_health.get("active"):
                log("replacement campaign finished")
                return
        if not supervisor_alive():
            if repair_state in {"repair_blocked", "finished_no_replacements_required"}:
                log("stopping on " + repair_state)
                return
            if (not (ROOT / "launch-once.marker").exists() and
                    original.get("state") in {"starting", "running", "held_low_disk", "finished"}):
                start_supervisor()
        time.sleep(60)


if __name__ == "__main__":
    main()
