"""Feed the verified Map and CMS lanes from the unattempted WZ7 assignment."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import json
import msvcrt
import time

from school_vab import ROOT, case


def lane(rows, capacity):
    with ThreadPoolExecutor(capacity) as pool:
        active = {}
        for family, bench, method, task in rows:
            if (ROOT / "STOP").exists() or (ROOT / "wz-vab-drain").exists():
                break
            directory = ROOT / "wz7-runs" / family / method / task
            if directory.exists():
                continue
            while len(active) >= capacity:
                done, _ = wait(active, return_when=FIRST_COMPLETED)
                for future in done:
                    key = active.pop(future)
                    try:
                        error = future.result()
                    except Exception as exc:
                        error = str(exc)
                    if error:
                        print(key, error, flush=True)
            active[pool.submit(case, family, method, task, bench)] = (family, method, task)
            time.sleep(.7)


if __name__ == "__main__":
    lock = (ROOT / "wz-vab-fill.lock").open("a+b")
    lock.seek(0)
    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    plan = json.loads((ROOT / "wz-remaining-vab.json").read_text())
    with ThreadPoolExecutor(2) as pool:
        map_lane = pool.submit(lane, plan["rows"]["map"], plan["capacity"])
        cms_lane = pool.submit(lane, plan["rows"]["shopping_admin"], 4)
        map_lane.result()
        cms_lane.result()
