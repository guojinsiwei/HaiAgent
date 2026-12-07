from pathlib import Path
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import os
import subprocess
import time

from official_recovery_dispatch import ROOT, BENCH, SCHOOL
import approved_1350_dispatch as native

BATCH = ROOT / "gemini38-20261115"
FAMILY = "gem38"
native.BATCH = BATCH


def stopped():
    return (ROOT / "STOP").exists() or (BATCH / "STOP").exists() or (BATCH / "provider-hold.json").exists()


def start(row):
    _, bench, method, tid = row["key"]
    slug = tid.replace("/*", "-all")
    claim = BATCH / "claims" / f"{bench}-{method}-{slug}"
    if stopped() or claim.exists():
        return
    conn = None
    try:
        if SCHOOL:
            from wz_native_fill import attached
            conn = attached(row["key"])
        if stopped():
            return
        with claim.open("x") as fp:
            json.dump(row, fp)
        with (BATCH / "logs" / claim.name).open("ab") as log:
            proc = subprocess.run([str(BENCH / ".venv/bin/python"), "-Bu", str(ROOT / f"gem38-{bench}.py"), FAMILY, method, tid],
                                  cwd=ROOT, stdin=conn or subprocess.DEVNULL, stdout=conn or log, stderr=log)
        result = BATCH / FAMILY / bench / method / slug / "result.json"
        if not result.exists():
            print("worker exit without result", row["key"], proc.returncode, flush=True)
    finally:
        if conn:
            conn.close()


def occupied(lanes):
    live = {}
    for p in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            args = p.read_bytes().split(b"\0")[:-1]
            if len(args) < 5 or b"python" not in args[0]:
                continue
            name = os.path.basename(os.fsdecode(args[-4]))
            family, method, tid = [v.decode() for v in args[-3:]]
            if family not in ("gpt", FAMILY) or not name.endswith(".py"):
                continue
            bench = next((b for b in ("webgames", "vab", "os2") if b in name), None)
            if name == "os_launch.py":
                bench = "os2"
            if name.endswith("wz_web.py"):
                bench = "webgames"
            if bench:
                live[(family,bench,method,tid)] = lanes.get((bench,method,tid),bench)
        except (UnicodeError,OSError):
            continue
    return live


def main():
    lock = (BATCH / "dispatcher.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    rows = json.loads((BATCH / "queue.json").read_text())
    lanes = {tuple(z["key"][1:]):z["lane"] for z in rows}
    buckets = defaultdict(deque)
    for z in rows:
        k,b,m,t = z["key"]
        if not (BATCH / "claims" / f"{b}-{m}-{t.replace('/*','-all')}").exists():
            buckets[(b,m)].append(z)
    from itertools import zip_longest
    order = sorted(buckets, key=lambda k: (k[1] != 'zh-b', k[1], k[0] != 'webgames', k[0]))
    todo = [z for block in zip_longest(*(buckets[k] for k in order)) for z in block if z]
    active = {}
    retry = {}
    with ThreadPoolExecutor(3) as pool:
        while (todo or active) and not stopped():
            for fut in list(active):
                if fut.done():
                    row = active.pop(fut)
                    try:
                        fut.result()
                    except Exception as err:
                        print(row["key"],type(err).__name__,str(err)[:100],flush=True)
                        if not (BATCH/"claims"/("-".join(row["key"][1:]).replace("/*","-all"))).exists():
                            todo.append(row)
                            retry[tuple(row["key"])] = time.monotonic()+45
            live = occupied(lanes)
            for row in active.values():
                live[tuple(row["key"])] = row["lane"]
            counts = Counter(live.values())
            for row in todo[:]:
                if len(active)>=3 or stopped():
                    break
                key = tuple(row["key"])
                lane = row["lane"]
                if retry.get(key,0)>time.monotonic() or counts[lane]>=2 and lane=="os2":
                    continue
                if lane=="webgames":
                    limit=json.loads((ROOT/"wz-capacity.json").read_text())["webgames_slots"] if SCHOOL else 18
                    if counts[lane]>=limit:continue
                elif lane=="os2":
                    if counts[lane]+counts["webgames"]>=34:continue
                else:
                    in_vab={k:{"lane":v,"key":k} for k,v in live.items() if k[1]=="vab"}
                    if not native.available(lane,in_vab,counts):continue
                todo.remove(row)
                active[pool.submit(start,row)]=row
                counts[lane]+=1
                live[key]=lane
            time.sleep(3)


if __name__ == "__main__":
    main()
