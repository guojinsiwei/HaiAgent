"""Isolated RelayCore DeepSeek 官K release. Preserve every old ledger and stop."""
import collections
import fcntl
import math
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import strict_roll as original
from strict_roll import api, runner, queue, stream, require, validate_design
from wire import ROOT, read, save, log, serial, sha, now, Fault

BASE = original.B
B = ROOT / "rollout-guank-1214-20261222"
OLD_ID = "e4e713f963d91d75efd41c602aca88238b52f914f7d00599e6ff9fc417f5b831"
MODEL = "deepseek-v4.1-flash-1214"
CFG = dict(group="DeepSeek 官K", model=MODEL, account_reasoning=False)
RATES = (.28, 1.12, .0056)
SOURCE = Path(__file__).name


def spent(root):
    ledger = {}
    for f in root.rglob("physical.jsonl"):
        for row in api.entries(f):
            ledger[row["uid"]] = row.get("charge", row["reserve"])
    return math.fsum(ledger.values())


def build():
    plan = read(BASE/"design.json")
    require(plan.pop("id") == OLD_ID == sha(serial(plan)), "parent changed")
    state = read(BASE/"state.json")
    require(state["plan"] == read(BASE/"USER-STOP")["plan"] == OLD_ID
            and state["phase"] == "paused" and not state["active"] and not state["scored"]
            and not any((BASE/"runs").rglob("official.json")), "parent no longer paused or graded")
    require(read(BASE/"offline.json")["verified"] == OLD_ID and
            all(sha((ROOT/k).read_bytes()) == h for k,h in plan["sources"].items())
            and sha(api.DEEP.read_bytes()) == plan["transport"], "source drift")
    groups = original.identify()
    require(sum(groups, []) == plan["points"] and original.schedule(groups, plan["rng"]) == plan["jobs"]
            and len(plan["jobs"]) == 150, "checkpoint or ordering drift")
    bank = runner.bank
    require(sha(bank.SEAL.read_bytes()) == plan["memory_lock"], "memory lock drift")
    mem = bank.memories(bank.mkplan())
    require(len(mem) == 30 and all(sha(v.encode()) == plan["memory"][k]["sha"] for k,v in mem.items()),
            "memory content changed")
    frozen = read(ROOT/"delta-lock.json")["sources"]
    require(len(frozen) == 44 and all(sha((ROOT/"frozen"/k).read_bytes()) == h for k,h in frozen.items()),
            "Delta changed")
    for p in plan["points"]:
        d = B/"points"/p["id"]
        d.mkdir(mode=0o700, parents=True, exist_ok=True)
        for name in ("ready.json","prior.json","prefix.json","tmp.tar","base.diff"):
            src = BASE/"points"/p["id"]/name
            if not (d/name).exists():
                shutil.copyfile(src, d/name)
            require(sha(src.read_bytes()) == sha((d/name).read_bytes()), "seed drift")
    used = math.ceil(max(spent(BASE), state["accounted_bound_cny"])*1e8)/1e8
    left = math.floor((plan["batch_ceiling_cny"]-used)*1e8)/1e8
    require(0 < left and left+used+plan["previous_accounted_cny"]+plan["pilot_accounted_cny"] <= 100.,
            "cumulative budget")
    plan["sources"][SOURCE] = sha(Path(__file__).read_bytes())
    plan.update(experiment=B.name, previous=OLD_ID, inherited=[], cfg=CFG, price_cny=RATES,
                batch_ceiling_cny=left, stopped_accounted_cny=used,
                transport_release=sha(serial(plan["sources"])), sample_check="preflight/gate.json")
    plan["id"] = sha(serial(plan))
    validate_design(plan)
    runner.B = api.B = api.deep.H = B
    runner.TOTAL, runner.REPEATS = left, plan["repeats"]
    api.CFG = runner.CFG = CFG
    require(not api.held() and not (B/"DRAIN").exists(), "paused")
    return readback(plan), mem


def readback(plan):
    import json
    plan = json.loads(serial(plan))
    if (B/"design.json").exists():
        require(read(B/"design.json") == plan, "design changed")
    return plan


def install(plan):
    auth = read(B/"binding.json")
    require(auth["group"] == CFG["group"] and auth["plan"] == plan["id"], "binding missing")
    def credential(group):
        require(group == CFG["group"], "unexpected group")
        path = api.wire.ACCESS.parent / auth["file"]
        require(path.parent == api.wire.ACCESS.parent and path.is_file() and not path.is_symlink()
                and path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o077, "bad credential")
        key = path.read_text().strip()
        require(key.startswith("sk-") and len(auth["suffix"]) == 4 and key.endswith(auth["suffix"]),
                "credential mismatch")
        return key
    def pricing(cfg):
        require(cfg == CFG, "wrong group or model")
        return RATES
    stream.base.token = credential
    api.deep.pricing = pricing
    send = stream.transport(api, plan["transport_release"])
    def guarded(folder, meta, cfg, msg, deadline=None):
        result, r = send(folder, meta, cfg, msg, deadline)
        if r.get("reasoning_present") or r.get("reasoning_bytes") or r.get("error") in (
                "temperature mismatch", "model mismatch", "unexpected CDN", "thinking on"):
            api.pause("sampling or backend mismatch")
            raise Fault("sampling or backend mismatch")
        return result, r
    api.deep.call = guarded


def probe(plan):
    root = B/"preflight"
    gate = root/"gate.json"
    if gate.exists():
        require(read(gate)["plan"] == plan["id"], "old gate")
        return
    api.route_check()
    send = api.deep.call
    lock = threading.Lock()
    balance = [spent(root)]
    def bounded(folder,meta,cfg,msg,deadline=None):
        reserve = (max(len(serial(msg))+8192,128000)*RATES[0]+msg["max_tokens"]*RATES[1])*2/1e6
        with lock:
            require(balance[0]+reserve <= min(1., plan["batch_ceiling_cny"]), "probe cap")
            balance[0] += reserve
        result, r = send(folder,meta,cfg,msg,deadline)
        with lock:
            balance[0] += r["charge"]-reserve
        if not result:
            raise Fault(r.get("error","probe failed"))
        return result,r
    api.deep.call = bounded
    prompts = ["Give a single short read-only Linux command to investigate unexpected Python import resolution.",
               "Give a single short read-only Linux command to investigate a flaky time-sensitive test.",
               "Give eight unrelated lower-case English nouns, separated by spaces."]
    def one(job):
        q,i,t = job
        d = root/f"sample-{q}-{i}-{t}"
        if not (d/"sample.json").exists():
            c = api.Client(d,"probe","synthetic-"+str(q),CFG,cap=.25)
            answer = c.ask([dict(role="user", content=prompts[q]+" Answer only, no explanation.")],
                           t,i,"temperature_check",512)
            save(d/"sample.json",dict(q=q,t=t,sha=sha(answer.strip().encode())))
        return read(d/"sample.json")
    jobs = [(q,i,t) for q in range(3) for i in range(8) for t in (.3,1.)]
    random.Random(1214).shuffle(jobs)
    samples = [one(jobs[0])]
    print("first response",samples[0],flush=True)
    with api.cf.ThreadPoolExecutor(4) as pool:
        samples.extend(pool.map(one, jobs[1:]))
    unique = [[len({s["sha"] for s in samples if s["q"]==q and s["t"]==t}) for t in (.3,1.)]
              for q in range(3)]
    print("unique replies by prompt at 0.3 / 1.0",unique,flush=True)
    data = subprocess.check_output([os.environ["DELTA_NODE"],str(ROOT/"roll_critic_check.mjs")],
                                  input=b'{"fixture":true}',timeout=20,cwd=ROOT)
    req=api.wire.json.loads(data)
    msg=[dict(role="system",content=req["system"]),dict(role="user",content=serial(req["payload"]).decode())]
    c=api.Client(root/"critic","delta","synthetic-index-copy",CFG,cap=.8)
    c.ask(msg,.3,0,"critic",plan["max_tokens"])
    row=list(api.entries(c.journal))[-1]
    require(row["critic_validation"]["ok"] and row.get("done"),"critic failed")
    rows=[r for f in root.rglob("physical.jsonl") for r in api.entries(f) if r["event"]=="ok"]
    require(len(rows)>=49 and all(r["tokens"]>0 and r.get("done") and r["returned"]==MODEL
            and not r["reasoning_present"] for r in rows) and not api.held(),"incomplete preflight")
    result=dict(plan=plan["id"],at=now(),responses=len(rows),unique=unique,spent=spent(root),
        versions={k:dict(collections.Counter(str(r.get(k)) for r in rows)) for k in
                 ("requested","returned","version","snapshot","fingerprint","echo")})
    save(gate,result)
    print("preflight",result,flush=True)
    api.deep.call=send


def main():
    os.umask(0o077)
    mode, = sys.argv[1:]
    require(mode in ("--offline","--deploy"), "unknown mode")
    B.mkdir(mode=0o700,exist_ok=True)
    locks=[]
    for d in (B,BASE,original.OLD,original.formal.PILOT):
        f=(d/"campaign.lock").open("a")
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        locks.append(f)
    plan,mem=build()
    rev=plan["transport_release"]
    counts=queue.precheck(runner,plan,rev)
    print(now(),plan["id"],plan["batch_ceiling_cny"],counts,flush=True)
    if mode=="--offline":
        require(counts["fresh"]==150,"already started")
        runner.test(plan,mem)
        save(B/"design.json",plan)
        return
    require(read(B/"design.json")==plan and read(B/"offline.json")["verified"]==plan["id"]
            and not counts["exhausted"],"not qualified")
    install(plan)
    probe(plan)
    require(not api.held() and not (B/"DRAIN").exists(),"held")
    runner.launch=queue.create_launch(runner,plan["id"],rev)
    held=api.held
    api.held=lambda: held() or (threading.current_thread() is threading.main_thread() and (B/"DRAIN").exists())
    log(B/"launch.jsonl",dict(plan=plan["id"],at=now(),pid=os.getpid(),counts=counts,release=rev))
    runner.supervise(plan,mem)


if __name__=="__main__":
    main()
