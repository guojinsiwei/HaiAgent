"""Recover the single-draw experiment after RelayCore upstream auth errors."""
import concurrent.futures
import fcntl
import os
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import single1214 as base
from single1214 import B, OLD, api, k, queue, runner, require, strict_report
from wire import ROOT, log, now, read, save, serial, sha

PLAN = "43fca202ef3769dc0599df53f458eeeaaf10c007e468dc52b3eb8d247b6780be"
REV = sha(Path(__file__).read_bytes())
M = B / "maintenance-502"
HOLD = B / "HOLD"
FIRST = {"at":"2026-12-22T15:43:45.436580+00:00","reason":"six engineering failures"}
AUTH = "upstream authentication failure"
PROBE_CAP = 1.0  # included, not additional to the original campaign bound


def auth_error(row):
    msg = str(row.get("error", "")).lower()
    return row.get("http") == 502 and any(t in msg for t in
        ("service authentication failed", "身份认证失败", "upstream authentication failed"))


def circuit(send, halt):
    # This runs inside the existing four-slot semaphore, before a retry or a new
    # request can acquire this slot. Return the actual receipt to both ledgers.
    def call(folder, meta, cfg, msg, deadline=None):
        output, row = send(folder, meta, cfg, msg, deadline)
        if auth_error(row):
            halt(AUTH, row)
        return output, row
    return call


def stop_once(reason, row=None):
    record = dict(at=now(), reason=str(reason)[:300], plan=PLAN, repair=REV)
    if row:
        record.update({key:row.get(key) for key in ("uid","request_id","http","error","task","arm")})
    try:
        with HOLD.open("xb") as f:
            f.write(serial(record))
    except FileExistsError:
        pass   # the six-failure fallback must not erase the first cause


def phase(name, **detail):
    record = dict(at=now(), plan=PLAN, repair=REV, pid=os.getpid(), phase=name, **detail)
    save(M/"state.json", record)
    log(M/"events.jsonl", record)
    print(record, flush=True)


def blocked(expected):
    return any((root/name).exists() for root in (ROOT,B)
               for name in ("STOP","USER-STOP","DRAIN","PAID_START_HOLD")) or (
        (ROOT/"HOLD").exists() or not HOLD.is_file() or HOLD.is_symlink() or read(HOLD)!=expected)


def check_plan():
    plan = read(B/"design.json")
    state = read(B/"state.json")
    hold = read(HOLD)
    require(hold == FIRST or (hold.get("plan")==PLAN and hold.get("repair")==REV and
            hold.get("reason")==AUTH), "unrelated hold")
    require(not blocked(hold) and state["phase"]=="paused" and not state["active"]
            and state["plan"]==plan["id"]==read(B/"offline.json")["verified"]==PLAN
            and sha(serial({x:y for x,y in plan.items() if x!="id"}))==PLAN, "not paused as expected")
    require(plan["cfg"]==k.CFG and plan["samples"]==1 and plan["api_slots"]==4
            and plan["workers"]==8 and (B/"points").resolve()==OLD/"points"
            and all(sha((ROOT/x).read_bytes())==v for x,v in plan["sources"].items())
            and sha(api.DEEP.read_bytes())==plan["transport"], "release drift")
    require(read(B/"binding.json")["suffix"]=="a713", "changed credential")
    runner.B = api.B = api.deep.H = k.B = B
    runner.TOTAL = plan["batch_ceiling_cny"]
    api.CFG = runner.CFG = k.CFG
    # This run has exactly one previous transport release. Keep its old attempt
    # numbers and marker hashes, giving the new release its own original limit.
    queue.LEGACY = plan["transport_release"]
    points, inherited = base.validate_design(plan)
    before = strict_report.summarize(B)["progress"]
    counts, grades, retries = Counter(), {}, []
    for j in plan["jobs"]:
        dest=runner.parent(j)
        if tuple(j) in inherited:
            require(dest.is_symlink() and dest.resolve()==OLD/dest.relative_to(B),"wrong inherited link")
            status="scored"
        else:
            require(not dest.is_symlink() and dest.resolve()==dest,"unsafe attempt")
            status,n,_,_,_=queue._inspect(runner,j,queue._identity(plan,points[j[0]],j),REV)
            if status=="retry":
                errors=[read(p)["error"] for p in dest.glob("attempt-*/failed.json")]
                require(len(errors)==n and all(e in ("held","paused","held or time exhausted") or
                        auth_error({"http":502,"error":e}) for e in errors), "unrelated failures")
                retries.append(j)
        counts[status]+=1
        if status=="scored":
            grade,=dest.glob("attempt-*/official.json")
            grades[str(grade.relative_to(B))]=sha(grade.read_bytes())
    require(counts["scored"]==state["scored"]==before["scored"] and
            not counts["exhausted"] and not counts["grade_only"],"unresolved attempt")
    if hold==FIRST:
        failed={tuple(r["job"]) for r in api.entries(B/"activity.jsonl") if r.get("error")}
        require(counts==Counter(scored=23,retry=18,fresh=109) and set(map(tuple,retries))==failed,
                "wrong interruption set")
    proof=M/"original.json"
    if not proof.exists():
        require(hold==FIRST,"missing original audit")
        save(proof,dict(plan=PLAN,grades=grades,retries=retries,old=queue.LEGACY,hold=hold))
    audit=read(proof)
    require(audit["plan"]==PLAN and all(grades.get(f)==v for f,v in audit["grades"].items()),
            "earlier score changed")
    require(k.spent(B) < runner.TOTAL, "batch budget exhausted")
    phase("verified",counts=dict(counts),accounted=k.spent(B),limit=runner.TOTAL)
    return plan,hold


def test_endpoint(plan,hold):
    """Probes only. Keep the actual task HOLD in place until the whole gate passes."""
    k.install(dict(plan,transport_release=REV))
    health = SimpleNamespace(B=B,CFG=api.CFG,deep=api.deep,held=lambda:blocked(hold))
    send = k.stream.transport(health,REV)
    def check(n):
        require(not blocked(hold),"hold changed")
        folder=M/"checks"/str(time.time_ns())/str(n)
        folder.mkdir(parents=True,exist_ok=False)
        meta=dict(task="synthetic-health",arm="health",role="probe",step=n,attempt=1,
                  temperature=1. if n%2 else .3,benchmark="SWE-Verified",trial=str(folder.relative_to(B)))
        msg=dict(messages=[dict(role="user",content=f"Test {n}. Output only the Linux command for printing the working directory.")],max_tokens=128)
        output,r=send(folder,meta,api.CFG,msg,time.monotonic()+90)
        log(M/"probes.jsonl",{key:r.get(key) for key in ("uid","request_id","event","http","error",
            "returned","snapshot","version","fingerprint","started","finished","tokens","charge","unknown")})
        if auth_error(r) or (r.get("http") in (502,503,504) and not output):
            return False
        require(output and r["returned"]==k.MODEL and r["done"] and r["tokens"]>0 and
                not r["reasoning_present"] and not r.get("unknown"), r.get("error","failed health check"))
        return True
    def budget(n):
        # Max of both price windows. No task workers while probing.
        reserve=n*(128000*k.RATES[0]+128*k.RATES[1])*2/1e6
        require(k.spent(B)+reserve<=runner.TOTAL and k.spent(M)+reserve<=PROBE_CAP,
                "probe or campaign budget reached")
    budget(1)
    api.route_check()
    if not check(0):
        return False
    budget(4)
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        results=list(pool.map(check,range(1,5)))
    return all(results)


def wait_ready(plan,hold,delay_first):
    failures=0
    while True:
        if failures or delay_first:
            delay=(120,300,600,900,1800)[min(max(failures-1,0),4)]
            phase("waiting_for_provider",next_check_epoch=time.time()+delay,
                  probe_bound=k.spent(M),accounted=k.spent(B))
            until=time.monotonic()+delay
            while time.monotonic()<until:
                require(not blocked(hold),"stopped during backoff")
                time.sleep(min(5,max(0,until-time.monotonic())))
        try:
            if test_endpoint(plan,hold):
                phase("provider_ready",probe_bound=k.spent(M))
                return
        except OSError as exc:
            phase("route_unavailable",error=type(exc).__name__)
        failures+=1


def run(plan,hold):
    require(not blocked(hold),"hold changed before launch")
    archived=M/("HOLD-"+str(time.time_ns())+".json")
    HOLD.rename(archived)
    try:
        require(read(archived)==hold,"concurrent pause")
        current,mem=base.build()
        require(current==plan and not api.held(),"plan drift")
        k.install(dict(plan,transport_release=REV))
        api.pause=stop_once
        api.deep.call=circuit(api.deep.call,stop_once)
        runner.launch=queue.create_launch(runner,PLAN,REV)
        normal=api.deep.held
        api.held=lambda: normal() or (threading.current_thread() is threading.main_thread() and (B/"DRAIN").exists())
        require(not api.held(),"paused at handoff")
        log(B/"launch.jsonl",dict(at=now(),pid=os.getpid(),plan=PLAN,release=REV,
                                 previous=queue.LEGACY,accounted=k.spent(B)))
        (B/"pid").write_text(str(os.getpid())+"\n")
        phase("dispatching",original_scores=23,repair_slots=18)
        runner.supervise(plan,mem)
    except BaseException:
        if not HOLD.exists():
            os.link(archived,HOLD)
        raise


def main():
    os.umask(0o077)
    require(sys.argv[1:] in (["--audit"],["--serve"]),"use --audit or --serve")
    locks=[]
    for d in (B,OLD,k.BASE,k.original.OLD,k.original.formal.PILOT):
        f=(d/"campaign.lock").open("a")
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        locks.append(f)
    M.mkdir(exist_ok=True)
    try:
        while True:
            plan,hold=check_plan()
            if sys.argv[1]=="--audit":
                return
            wait_ready(plan,hold,hold!=FIRST)
            plan2,hold2=check_plan()
            require(plan==plan2 and hold==hold2,"campaign changed during wait")
            run(plan,hold)
            state=read(B/"state.json")
            phase(state["phase"],scored=state["scored"],failed=state["failed"])
            if not HOLD.exists() or read(HOLD).get("reason")!=AUTH:
                return
    except Exception as exc:
        phase("needs_review",error=api.redact(exc))
        raise


if __name__=="__main__":
    main()
