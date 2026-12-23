"""One solver sample per turn, retaining only unchanged, graded controls."""
import fcntl
import json
import math
import os
import sys
import tempfile
import threading
from collections import Counter
from pathlib import Path

import official1214 as k
import strict_report
from strict_roll import api, runner, queue, require, validate_design
from wire import ROOT, read, save, log, serial, sha, now

OLD = k.B
B = ROOT / "rollout-single-1214-20261222"
PARENT = "41e1265ce827185dcf8f858f1bf2e9f755d370cf1381a8b7cbc0b8109c73ee92"


def check_solver(events, arm, turns):
    calls = [r for r in events if r["type"] == "model" and r["role"] == "solver"]
    require([r["index"] for r in calls] == list(range(turns)) and
            all(r["temperature"] == (1.0 if arm == "high" else .3) for r in calls)
            and not any(r["type"] == "draw" for r in events), "not single sampling")


def build():
    old = read(OLD/"design.json")
    state = read(OLD/"state.json")
    require(old.pop("id") == PARENT == sha(serial(old)) == state["plan"] ==
            read(OLD/"USER-STOP")["plan"] and state["phase"] == "paused" and not state["active"],
            "parent not paused or changed")
    require(old["cfg"] == k.CFG and old["temperature"] == dict(high=1., rb=.3, delta=.3)
            and old["samples"] == 3 and old["repeats"] == 10 and old["turns"] == 32
            and old["workers"] == 8 and old["api_slots"] == 4, "configuration drift")
    require(all(sha((ROOT/name).read_bytes()) == h for name,h in old["sources"].items())
            and sha(api.DEEP.read_bytes()) == old["transport"], "source changed")
    groups = k.original.identify()
    require(sum(groups,[]) == old["points"] and old["jobs"] == k.original.schedule(groups,old["rng"])
            and len(old["jobs"]) == 150, "fork selection or ordering changed")
    frozen = read(ROOT/"delta-lock.json")["sources"]
    require(len(frozen)==44 and all(sha((ROOT/"frozen"/name).read_bytes())==h for name,h in frozen.items()),
            "controller changed")
    bank = runner.bank
    require(sha(bank.SEAL.read_bytes()) == old["memory_lock"], "memory lock changed")
    mem = bank.memories(bank.mkplan())
    require(len(mem)==30 and all(sha(v.encode())==old["memory"][t]["sha"] for t,v in mem.items()),
            "memory changed")
    for point in old["points"]:
        src = OLD/"points"/point["id"]
        for name,field in [("prefix.json","prefix_hash"),("tmp.tar","tmp"),("base.diff","patch")]:
            require(sha((src/name).read_bytes()) == point[field], "seed drift")
    gate = read(OLD/"preflight/gate.json")
    require(gate["plan"]==PARENT and gate["versions"]["returned"]=={k.MODEL:49},
            "missing same-backend preflight")
    prior = strict_report.summarize(OLD)
    require(prior["progress"]["scored"] == state["scored"], "unsettled score")
    inherited = []
    for job in old["jobs"]:
        pid,i,a = job
        if a == "high":
            continue
        d = OLD/"runs"/pid/str(i)/a
        grades = list(d.glob("attempt-*/official.json"))
        if grades:
            trial = grades[0].parent
            solved = read(trial/"solved.json")
            check_solver(list(api.entries(trial/"events.jsonl")),a,solved["turns"])
            good = [r for r in api.entries(trial/"physical.jsonl") if r["event"]=="ok"]
            require(sum(r["role"]=="solver" for r in good)==solved["turns"] and
                    all(r["group"]==k.CFG["group"] and r["requested"]==r["returned"]==k.MODEL
                        and not r["reasoning_present"] and r["temperature"]==.3 for r in good),
                    "incompatible control")
            inherited.append(job)
    used = math.ceil(max(k.spent(OLD),state["accounted_bound_cny"])*1e8)/1e8
    left = math.floor((old["batch_ceiling_cny"]-used)*1e8)/1e8
    require(0<left and left+used<=old["batch_ceiling_cny"]+1e-10,"budget")
    plan = dict(old, experiment=B.name, previous=PARENT, inherited=inherited,
                samples=1, batch_ceiling_cny=left, previous_three_draw_accounted_cny=used,
                high="Fixed requested T=1.0, one solver sample. No reranking, resampling or annealing.",
                sampling="One successful solver reply per round per arm. Role calls and transport retries logged separately. Compare across ten independent continuations per checkpoint.",
                sample_check=dict(parent=PARENT,preflight_sha=sha(serial(gate)),temperature_echo=False))
    plan["sources"][Path(__file__).name] = sha(Path(__file__).read_bytes())
    plan["transport_release"] = sha(serial(plan["sources"]))
    plan["id"] = sha(serial(plan))
    validate_design(plan)
    runner.B = api.B = api.deep.H = k.B = B
    runner.TOTAL,runner.REPEATS = left,plan["repeats"]
    runner.CFG = api.CFG = k.CFG
    require(not api.held() and not (B/"DRAIN").exists(),"paused")
    return plan,mem


def prepare(plan,mem):
    require(not (B/"launch.jsonl").exists(), "already started")
    if not (B/"points").exists():
        (B/"points").symlink_to(OLD/"points",target_is_directory=True)
    for job in plan["inherited"]:
        dest = runner.parent(job)
        dest.parent.mkdir(parents=True,exist_ok=True)
        if not dest.exists():
            dest.symlink_to(OLD/dest.relative_to(B),target_is_directory=True)
    save(B/"design.json",plan)
    auth=read(OLD/"binding.json")
    require(auth["plan"]==PARENT and auth["group"]==k.CFG["group"],"binding drift")
    save(B/"binding.json",dict(auth,plan=plan["id"],at=now()))
    class SingleStub:
        def __init__(self,*args,**kwargs):
            self.spent=0
            self.calls=0
        def ask(self,messages,t,i,role,limit):
            if role=="solver":
                self.calls+=1
                require(self.calls==1 and i==0, "extra solver call")
                return "CHECK: inspect commit\n"+chr(96)*3+"bash\ngit rev-parse HEAD\n"+chr(96)*3
            if role=="semantic_planner":
                return json.dumps(dict(task_model=dict(problem="Check the issue",environment="Python",unknowns=[]),
                    new_routes=[dict(hypothesis="Check invariants",mechanism="trace impact",target="source",
                    steps=["inspect","compare"],progress_signal="new result",abandon_when="unchanged",evidence_ids=["E1"],
                    evaluation=dict(suitability=.8,disposition="retain",reason="observed",evidence_ids=["E1"]))],
                    existing_evaluations={},reason="start here",evidence_ids=["E1"]))
            return "{}"
    def replay(point):
        with tempfile.TemporaryDirectory(dir=B) as tmp:
            for a in plan["arms"]:
                d=Path(tmp)/a
                r=runner.run_one(d,B/"points"/point["id"],point,a,0,dict(plan,turns=1),
                                mem[point["task"]] if a=="rb" else "",SingleStub)
                ev=list(api.entries(d/"events.jsonl"))
                check_solver(ev,a,1)
                tools=[x for x in ev if x["type"]=="tool"]
                require(len(tools)==1 and tools[0]["output"].strip()==point["commit"] and not r["changed"],
                        "unexpected execution")
                if a=="delta":
                    require(any(v["event"]=="roll_initial_plan" and v["accepted"] for x in ev
                                for v in x.get("events",[])), "planner missing")
        print("single replay passed",point["task"],flush=True)
    with api.cf.ThreadPoolExecutor(4) as pool:
        list(pool.map(replay,plan["points"]))
    save(B/"offline.json",dict(at=now(),verified=plan["id"],replays=15,paid=0))


def main():
    os.umask(0o077)
    mode,=sys.argv[1:]
    require(mode in ("--start","--resume"),"unknown mode")
    B.mkdir(mode=0o700,exist_ok=True)
    locks=[]
    for root in (B,OLD,k.BASE,k.original.OLD,k.original.formal.PILOT):
        f=(root/"campaign.lock").open("a")
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        locks.append(f)
    plan,mem=build()
    inherited=set(map(tuple,plan["inherited"]))
    print(now(),plan["id"],"retained",Counter(a for _,_,a in inherited),"cap",runner.TOTAL,flush=True)
    if mode=="--start":
        prepare(plan,mem)
    require(read(B/"design.json")==plan and read(B/"offline.json")["verified"]==plan["id"]
            and (B/"points").resolve()==OLD/"points","invalid release")
    rev=plan["transport_release"]
    points={p["id"]:p for p in plan["points"]}
    for j in plan["jobs"]:
        dest=runner.parent(j)
        if tuple(j) in inherited:
            require(dest.is_symlink() and dest.resolve()==OLD/dest.relative_to(B),"control link changed")
        else:
            require(not dest.is_symlink() and dest.resolve()==dest,"unsafe new slot")
            status=queue._inspect(runner,j,queue._identity(plan,points[j[0]],j),rev)[0]
            require(status!="exhausted","exhausted slot")
    require(strict_report.summarize(B)["progress"]["inherited"]==len(inherited),"invalid inherited scores")
    k.install(plan)
    runner.launch=queue.create_launch(runner,plan["id"],rev)
    held=api.held
    api.held=lambda: held() or (threading.current_thread() is threading.main_thread() and (B/"DRAIN").exists())
    require(not api.held(),"paused")
    log(B/"launch.jsonl",dict(at=now(),plan=plan["id"],pid=os.getpid(),retained=len(inherited),release=rev))
    runner.supervise(plan,mem)


if __name__=="__main__":
    main()
