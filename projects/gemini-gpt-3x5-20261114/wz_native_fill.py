"""Run untouched WZ7 tasks locally with one metered socket session per episode."""
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import shutil
from pathlib import Path
import socket
import subprocess
import time

root = Path(__file__).resolve().parent
bench = root.parent / "vab-webarena-lite-20261112"
network = root / "relay-network"


def attached(row):
    session = socket.socket(socket.AF_UNIX)
    try:
        session.settimeout(150)
        session.connect(str(network / "meter.sock"))
        hello = {"key": row, "auth": (network / "bridge-auth").read_text().strip()}
        session.sendall(json.dumps(hello).encode() + b"\n")
        with session.makefile("rb", buffering=0) as reader:
            if json.loads(reader.readline(100)) != {"ready": True}:
                raise RuntimeError("Meter not ready")
        session.settimeout(None)
        return session
    except BaseException:
        session.close()
        raise


def run(row):
    family, benchmark, method, tid = row
    target = root / "runs" / family / benchmark / method / tid.replace("/*", "-all")
    claim = root / "native-claims" / "-".join((family, benchmark, method, target.name))
    is_recovery = (target / "retry-network-once.json").is_file()
    if is_recovery:
        claim = claim.with_name(claim.name+"-network-repair")
    with attached(row) as session:
        if (target.exists() and not is_recovery) or (target/"result.json").exists() or (root / "STOP").exists():
            return
        try:
            claim.touch(exist_ok=False)
        except FileExistsError:
            return
        script = "wz_web.py" if benchmark == "webgames" else "vab.py"
        with claim.with_suffix(".log").open("ab") as log:
            subprocess.run([bench / ".venv/bin/python", "-Bu", root / script, family, method, tid],
                           cwd=root, stdin=session, stdout=session, stderr=log)


def main():
    cms_only = (root / "native-cms.enabled").exists()
    lock = (root / ("native-cms.lock" if cms_only else "native-dispatch.lock")).open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    (root / "native-claims").mkdir(exist_ok=True)
    meta = {str(t["task_id"]).zfill(3): t for t in
            json.loads((bench / "runtime/config_files/wa/test_webarena_lite.raw.json").read_text())}
    proof = json.loads((root / "map-capacity.json").read_text())
    assert proof["cleanup"] and proof["backend"] == json.loads((bench / "receipts/cube-map-20261114/backend.json").read_text())
    limits = {"map": proof["verified_concurrency"], "webgames": 28}
    if cms_only:
        limits = {"shopping_admin": 36}
    queues = {s: deque() for s in limits}
    for row in sorted(json.loads((root / "wz7.json").read_text())["tasks"], key=lambda row:(row[3],row[0],row[2])):
        f,b,m,t = row
        slug = t.replace("/*", "-all")
        target=root/"runs"/f/b/m/slug
        retry=(target/"retry-network-once.json").is_file() and not (target/"result.json").exists()
        claim=root/"native-claims"/"-".join((f,b,m,slug))
        if retry:
            claim=claim.with_name(claim.name+"-network-repair")
        if (target.exists() and not retry) or claim.exists():
            continue
        if b == "vab":
            v = meta[t]
            if len(v["sites"]) != 1 or v.get("require_reset") or "fuzzy_match" in json.dumps(v["eval"]):
                continue
            lane = v["sites"][0]
        else:
            lane = b
        if lane in queues:
            if cms_only and int(t)<100 and not retry:
                continue
            queues[lane].append(row)
    # Live pilot. Raise admission only after independent clones return readiness
    # receipts, and reduce admission immediately when host headroom disappears.
    cms_limit = 4
    active = {}
    with ThreadPoolExecutor(36) as pool:
        while (any(queues.values()) or active) and not (root / "STOP").exists():
            for future in list(active):
                if future.done():
                    lane, row = active.pop(future)
                    try:
                        future.result()
                    except Exception as exc:
                        # An attachment failed before claim and worker creation.
                        queues[lane].appendleft(row)
                        print("attachment", type(exc).__name__, flush=True)
                        time.sleep(2)
            counts = Counter(lane for lane,_ in active.values())
            if cms_only:
                # Include browsers inherited from a previous coordinator.
                site_root=bench/"receipts"/root.name
                ready=sum(not (p.parent/"shopping-admin-cleanup.json").exists()
                          for pattern in ("*/*/*/shopping-admin-lease.json",
                                          "*/*/*/network-repair-001/shopping-admin-lease.json")
                          for p in site_root.glob(pattern))
                if ready >= max(2, cms_limit//2):
                    cms_limit = min(36, max(cms_limit, ready + 8))
                available = int(next(s.split()[1] for s in Path("/proc/meminfo").read_text().splitlines()
                                     if s.startswith("MemAvailable:"))) / 1024**2
                pressure = float(Path("/proc/pressure/io").read_text().splitlines()[0].split("avg10=")[1].split()[0])
                capacity = int(max(0, available-40)//7)
                limits["shopping_admin"] = min(cms_limit, counts["shopping_admin"]+capacity)
                if pressure >= 15 or shutil.disk_usage("/data/docker").free < 200*1024**3:
                    limits["shopping_admin"] = 0
            for lane, queue in queues.items():
                if queue and counts[lane] < limits[lane] and len(active) < 36:
                    row = queue.popleft()
                    active[pool.submit(run,row)] = lane,row
            time.sleep(.55)


if __name__ == "__main__":
    main()
