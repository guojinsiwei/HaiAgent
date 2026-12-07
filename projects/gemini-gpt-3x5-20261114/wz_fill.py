"""Keep lightweight WZ7 browsers fed while separate heavy site leases initialize."""
from concurrent.futures import ThreadPoolExecutor
import json
import msvcrt
import time
from school_vab import ROOT,case

lock=(ROOT/"wz-fill.lock").open("a+b")
lock.seek(0)
msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
policy=json.loads((ROOT/"wz-capacity.json").read_text())
rows=json.loads((ROOT/"wz7-web-transfer.json").read_text())
def worker(row):
    family,_,method,tid=row
    slug=tid.replace("/*","-all")
    if (ROOT/"STOP").exists() or (ROOT/"wz7-web-runs"/family/method/slug).exists():
        return
    try:
        case(family,method,tid,"webgames")
    except Exception as error:
        print(family,method,tid,type(error).__name__,str(error)[:200],flush=True)

with ThreadPoolExecutor(policy["webgames_slots"]) as pool:
    futures=[]
    for row in rows:
        if (ROOT/"STOP").exists():
            break
        futures=[f for f in futures if not f.done()]
        while len(futures)>=policy["webgames_slots"]:
            time.sleep(.5)
            futures=[f for f in futures if not f.done()]
        futures.append(pool.submit(worker,row))
        time.sleep(.7)
