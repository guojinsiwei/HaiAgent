"""Own one recovery attempt per approved key, reusing the original native workers."""
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import fcntl
import json
import os
from pathlib import Path
import socket
import subprocess
import time

ROOT = Path(__file__).resolve().parent
BATCH = ROOT/"official-recovery-20261115"
SCHOOL = socket.gethostname().upper() == "WZ7"
SHARD = ROOT.parent/"osworld-migration-20261112/vab-shard-20261114"
BENCH = (ROOT.parent if SCHOOL else SHARD/"school-root")/"vab-webarena-lite-20261112"


def available(lane, active, counts):
    if SCHOOL:
        if lane == "map":
            limit = json.loads((ROOT/"map-capacity.json").read_text())["verified_concurrency"]
            return counts[lane] < limit
        memory = int(next(line.split()[1] for line in Path("/proc/meminfo").read_text().splitlines()
                          if line.startswith("MemAvailable:"))) / 1024**2
        pressure = float(Path("/proc/pressure/io").read_text().split("avg10=")[1].split()[0])
        fs = os.statvfs("/data/docker")
        return memory > 47 and pressure < 15 and fs.f_bavail * fs.f_frsize > 200*1024**3
    if lane == "os2":
        return counts[lane] < 24
    if lane == "reddit" and counts[lane] >= 1:
        return False
    if lane != "reddit":
        proof = json.loads((SHARD/"original-site-expansion-20261114/LIVE-STATUS.json").read_text())
        if counts[lane] >= proof["site"][lane]["peak"]:
            return False
    # The native launcher shares two cold-start locks with a finite acquisition deadline.
    waiting = 0
    for item in active.values():
        if item["lane"] != "os2":
            f,b,m,t = item["key"]
            if not list((BENCH/"receipts"/ROOT.name/f/m/t/BATCH.name).glob("*-lease.json")):
                waiting += 1
    return waiting < 5


def run(item):
    key = item["key"]
    f,b,m,t = key
    claim = BATCH/"claims"/"-".join(key)
    if (ROOT/"STOP").exists() or claim.exists():
        return
    wire = None
    if SCHOOL:
        from wz_native_fill import attached
        wire = attached(key)
    try:
        if (ROOT/"STOP").exists():
            return
        try:
            claim.touch(exist_ok=False)
        except FileExistsError:
            return
        with (BATCH/"logs"/claim.name).open("ab") as log:
            subprocess.run([str(BENCH/".venv/bin/python"),"-Bu",ROOT/("official-recovery-"+b+".py"),f,m,t],
                           cwd=ROOT,stdin=wire or subprocess.DEVNULL,stdout=wire or log,stderr=log,check=True)
    finally:
        if wire is not None:
            wire.close()


def inherited(rows):
    processes = {}
    for p in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            args = p.read_bytes().split(b"\0")[:-1]
            if len(args) < 5:
                continue
            f,m,t = (v.decode() for v in args[-3:])
            for bench in ("vab","os2"):
                key = (f,bench,m,t)
                if key in rows and args[-4] == os.fsencode(ROOT/f"official-recovery-{bench}.py"):
                    processes[p] = rows[key]
        except (OSError, UnicodeError):
            continue
    return processes


def upstream_unavailable():
    newest_success = 0
    failures = []
    for subpath in ("requests", "episode/requests"):
        for file in (BATCH/"gemini").glob("*/*/*/"+subpath+"/*.json"):
            try:
                receipt = json.loads(file.read_text())
            except (ValueError,OSError):
                continue
            when = receipt.get("ended") or 0
            if receipt.get("state") == "responded":
                newest_success = max(newest_success,when)
            if receipt.get("status") in (502,503):
                failures.append(when)
    return sum(t > newest_success for t in failures) >= 3


def main():
    with (BATCH/"dispatcher.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        rows = {tuple(x["key"]):x for x in json.loads((BATCH/"queue.json").read_text()) if not x.get("prior")}
        previous = inherited(rows)
        todo = [x for x in rows.values() if not (BATCH/"claims"/"-".join(x["key"])).exists()]
        todo.sort(key=lambda x:x["key"][0] != "gpt")
        active = {}
        maximum = 34 if SCHOOL else 48
        retry_at = {}
        canary = BATCH/"provider-backoff.json"
        next_check = 0
        unavailable = False
        with ThreadPoolExecutor(max_workers=maximum) as pool:
            while (todo or active or previous) and not (ROOT/"STOP").exists():
                previous = {p:v for p,v in previous.items() if p.exists()}
                if not SCHOOL and time.monotonic() >= next_check:
                    unavailable = upstream_unavailable()
                    next_check = time.monotonic()+15
                    if unavailable and not canary.exists():
                        canary.write_text(json.dumps({"next":time.time()+180,"interval":180}))
                    if not unavailable and canary.exists():
                        canary.unlink()
                for fut in list(active):
                    if not fut.done():
                        continue
                    row = active.pop(fut)
                    try:
                        fut.result()
                    except Exception as exc:
                        key = "-".join(row["key"])
                        print(key,type(exc).__name__,flush=True)
                        if not (BATCH/"claims"/key).exists():
                            retry_at[key] = time.monotonic()+30
                            todo.append(row)
                occupied = previous.copy()
                occupied.update(active)
                counts = Counter(r["lane"] for r in occupied.values())
                for row in todo[:]:
                    if len(occupied) >= maximum:
                        break
                    if retry_at.get("-".join(row["key"]),0) > time.monotonic():
                        continue
                    probe = unavailable and row["key"][0] == "gemini"
                    if probe and time.time() < json.loads(canary.read_text())["next"]:
                        continue
                    if available(row["lane"],occupied,counts):
                        if probe:
                            interval = min(900, 2*json.loads(canary.read_text())["interval"])
                            canary.write_text(json.dumps({"next":time.time()+interval,"interval":interval,"key":row["key"]}))
                        todo.remove(row)
                        future = pool.submit(run,row)
                        active[future] = row
                        occupied[future] = row
                        counts[row["lane"]] += 1
                time.sleep(2)


if __name__ == "__main__":
    main()
