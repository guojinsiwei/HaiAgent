"""Work-conserving, bounded dispatch over new experiment keys only."""
from concurrent.futures import ThreadPoolExecutor
from collections import Counter, deque
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from relay import request

ROOT=Path(__file__).resolve().parent
BASE=Path("/mnt/data3/surf3/osworld-migration-20261112")
SHARD=BASE/"vab-shard-20261114"
VAB=SHARD/"school-root/vab-webarena-lite-20261112"
PY=VAB/".venv/bin/python"
lock=(ROOT/"dispatch.lock").open("a")
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
tasks=json.loads((ROOT/"surf3.json").read_text())["tasks"]
source=json.loads((VAB/"runtime/config_files/wa/test_webarena_lite.raw.json").read_text())
sites={str(t["task_id"]).zfill(3):t for t in source}
site_limits={"reddit":1,"shopping":1,"gitlab":1}
capacity_proof=SHARD/"original-site-expansion-20261114/LIVE-STATUS.json"
if capacity_proof.exists():
    measured=json.loads(capacity_proof.read_text())["site"]
    for site in ("shopping","gitlab"):
        site_limits[site]=max(1,min(21,int(measured[site]["peak"])))
claims=ROOT/"claims"
claims.mkdir(exist_ok=True)
logdir=ROOT/"logs"
logdir.mkdir(exist_ok=True)
lanes={}
os_preflight=json.loads((ROOT/"os-native-preflight.json").read_text())
os_ready={row["task_id"] for row in os_preflight if row.get("supported") and row.get("split")=="heldout"}
if not os_ready:
    raise RuntimeError("No held-out OS2 task passed native preflight")
for family,bench,method,tid in tasks:
    if bench=="vab":
        task=sites[tid]
        if len(task["sites"])!=1 or task["sites"][0] not in ("gitlab","shopping","reddit") or task.get("require_reset") or "fuzzy_match" in json.dumps(task["eval"]):
            continue
    if bench=="os2" and (tid in ("074","075","079","087") or tid not in os_ready):
        continue
    slug=tid.replace("/*","-all")
    if (ROOT/"runs"/family/bench/method/slug).exists() or (claims/"-".join((family,bench,method,slug))).exists():
        continue
    lanes.setdefault((family,bench,method),deque()).append(tid)


def job(key,tid):
    family,bench,method=key
    slug=tid.replace("/*","-all")
    name="-".join((*key,slug))
    out=ROOT/"runs"/family/bench/method/slug
    if out.exists():
        return
    try:
        (claims/name).touch(exist_ok=False)
    except FileExistsError:
        return
    if bench=="webgames":
        cmd=[PY,"-Bu",ROOT/"webgames.py","worker",family,method,tid]
    else:
        cmd=[PY,"-Bu",ROOT/("vab.py" if bench=="vab" else "os_launch.py"),family,method,tid]
    with (logdir/name).open("ab") as log:
        proc=subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=log,stderr=log)
    if not (out/"result.json").exists():
        (claims/(name+".exit")).write_text(str(proc.returncode))
        return "worker exit "+str(proc.returncode)
    verdict=json.loads((out/"result.json").read_text())
    if verdict.get("score",verdict.get("official_score")) is None:
        return str(verdict.get("error",verdict.get("reason","unscored")))[:200]


if __name__=="__main__":
    active={}
    inherited={}
    for cmdline in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            args=cmdline.read_bytes().decode().split("\0")
            if (cmdline.parent/"cwd").resolve()!=ROOT:
                continue
            for script,resource in (("os_launch.py","os2"),("webgames.py","webgames"),("vab.py","vab")):
                if str(ROOT/script) in args:
                    if resource=="vab":
                        resource=sites[args[-2]]["sites"][0]
                    inherited[cmdline]=resource
        except (OSError,UnicodeError,KeyError):
            continue
    checks={}
    ready_until={}
    next_check={"gpt":0,"gemini":0}
    keys=deque(lanes)
    with ThreadPoolExecutor(54) as pool, ThreadPoolExecutor(2) as probes:
        while lanes or active:
            for future in list(active):
                if future.done():
                    k=active.pop(future)
                    try:
                        error=future.result()
                    except Exception as exc:
                        error=str(exc)
                    if error:
                        print("case error", k, error, flush=True)
            if (ROOT/"STOP").exists():
                break
            now=time.monotonic()
            for family in next_check:
                check=checks.get(family)
                if check is not None and check.done():
                    try:
                        check.result()
                        ready_until[family]=now+120
                        next_check[family]=now+90
                    except Exception as exc:
                        ready_until[family]=0
                        next_check[family]=now+12
                        print("waiting for RelayCore",family,type(exc).__name__,flush=True)
                    del checks[family]
                if family not in checks and now>=next_check[family]:
                    checks[family]=probes.submit(request,family,"/v1/models")
            counts=Counter(active.values())
            inherited={path:value for path,value in inherited.items() if path.exists()}
            counts.update(inherited.values())
            for _ in range(len(keys)):
                if len(active)+len(inherited)>=54:
                    break
                key=keys.popleft()
                ids=lanes[key]
                if not ids:
                    del lanes[key]
                    continue
                keys.append(key)
                family,bench,method=key
                if now>=ready_until.get(family,0):
                    continue
                # Legacy lane dispatchers finish their registered work before handover.
                if bench=="webgames" and method in ("vlaa-gui","agent-s3","zh-b"):
                    with (ROOT/("webgames-"+family+".lock")).open("a") as h:
                        try:
                            fcntl.flock(h,fcntl.LOCK_EX|fcntl.LOCK_NB)
                        except BlockingIOError:
                            continue
                if bench=="os2" and counts["os2"]>=24:
                    continue
                resource=bench
                if bench=="vab":
                    available=next((tid for tid in ids if counts[sites[tid]["sites"][0]]<site_limits[sites[tid]["sites"][0]]),None)
                    if available is None:
                        continue
                    ids.remove(available)
                    resource=sites[available]["sites"][0]
                else:
                    available=ids.popleft()
                if (ROOT/"STOP").exists():
                    continue
                active[pool.submit(job,key,available)]=resource
                counts[resource]+=1
            time.sleep(1)
