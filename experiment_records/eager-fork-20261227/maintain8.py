"""Shared 8-slot pool for the sealed EAGer branches. Never resample a plan."""
import concurrent.futures as cf
import fcntl, importlib, importlib.util, json, math, os, sys, time, traceback
from pathlib import Path

C = Path(__file__).resolve().parent
B = Path.cwd()
tag = B.name.split("-")[1]
api = importlib.import_module("launch" if tag == "tba" else "launch_swe")
from seed import gate as g, read, save, serial, log, require, sha, now, redact
H = read(C/"handoff8.json")
jobs = H["batches"]
info = jobs[tag]
require(C.parent == B.parent and B == C.parent/("eager-"+tag+"-20261227") and
        H["workers"] == H["api_limit"] == 8 and set(jobs)=={"swe0","swe1","tba"}, "wrong pool")
locked = (B/"eager8.lock").open("a")
fcntl.flock(locked, fcntl.LOCK_EX | fcntl.LOCK_NB)
reserved = {tuple(x) for x in info["reserved"]}

def legacy():
    active = {}
    for label, batch in jobs.items():
        base = C.parent/("eager-"+label+"-20261227")
        state = read(base/"state-eager.json")
        require(state["plan"]==batch["plan"] and state["waiting"]==0, "legacy queue is not drained")
        active[label] = {tuple(x) for x in state["running"]}
    return active

def slot():
    # Legacy live count can only decrease after all waiting lists have reached zero.
    first = sum(map(len,legacy().values()))
    for i in range(first,8):
        f = (C/("shared8-%d.lock"%i)).open("a")
        try:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            return f
        except BlockingIOError:
            f.close()

def setup():
    plan,pts=api.backend.prepare()
    require(plan==api.planload() and info["plan"]==plan["id"] and
            info["points"]=={p["id"]:p["task"] for p in pts}, "plan drift")
    leaves,totals=api.validate(plan,pts)
    require(all(len(x)==api.M for x in leaves.values()) and len(pts)*api.M==50,"allocation drift")
    api.install(leaves)
    if tag=="tba":
        source=B/"decision_feedback.py"
        digest="db67312bc0c850f570ea8b4b6d66d2b71987c759920f2a9ce15706f2984e1d0b"
    else:
        source=B/"maintenance/decision_feedback.py"
        digest="de0756ca7d9b6cf83340a065e05596d0afbab1b526c078810e9e58a855efe3fc"
    require(sha(source.read_bytes())==digest,"feedback drift")
    spec=importlib.util.spec_from_file_location("rejection_feedback",source)
    fb=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fb)
    call=g._call
    def keep_plan(directory,state,meta,msg):
        if meta["role"] in g.SOLVER and meta.get("recovery") and meta["step"]>0:
            d=Path(directory)
            leaf=leaves[d.parents[2].name][int(d.parents[1].name)]
            initial=dict(msg,messages=msg["messages"][:-1])
            if sha(serial(initial))==leaf["input_sha"]:
                msg=dict(msg,messages=initial["messages"]+[
                    dict(role="assistant",content=leaf["plan"]),
                    dict(role="user",content="Resume the task using the available tools. The proposed plan has not yet been executed."),
                    msg["messages"][-1]])
                log(d/"recovery8.jsonl",dict(at=now(),step=meta["step"],leaf=leaf["text_sha"],request=sha(serial(msg))))
        return call(directory,state,meta,msg)
    g._call=keep_plan
    fb.install()
    return plan,pts,leaves,fb,digest

def retry_ok(d,k,n):
    require((d/"interruption.json").exists() and not any((d/f).exists() for f in
       ("official.json","assessment-error.json","audit/official.json","solved.json","grades")),"check grading")
    job=read(d/"job.json")
    m=read(d/"meter.json")
    leaf=leaves[k][n]
    require(m["failed"] and not m["offline"] and read(d/"injected.json")["plan_sha"]==leaf["text_sha"],"failed branch identity")
    rows=[json.loads(l) for l in (d/"physical.jsonl").read_bytes().splitlines()]
    starts=[r["uid"] for r in rows if r["event"]=="start"]
    done=[r for r in rows if r["event"]!="start"]
    require(starts==[r["uid"] for r in done if r["posted"]] and len(set(starts))==len(starts)
            and len(done)==m["physical"] and sum(r.get("tokens",0) for r in done)==m["tokens"]
            and math.isclose(math.fsum(r["charge"] for r in done),m["spent"],abs_tol=1e-8), "ledger mismatch")
    for r in done:
        require(not r.get("unknown") and r["plan"]==plan["id"] and r["trial"]==job["id"]
                and r["task"]==leaf["task"] and r["arm"]=="high" and r["eager_plan_sha"]==leaf["text_sha"]
                and r["eager_repeat"]==n and (not r["posted"] or (r["returned"]==r["requested"]==api.CFG["model"]
                and r["fingerprint"]==api.FP and r["done"] and r["http"]==200 and r["request_id"]
                and r["route"]["peer"]=="offline-peer-8.invalid" and r["route"]["fallback"] is False)), "unsettled or changed provider")
    r=done[-1]
    require(r["event"]=="error" and r["error"] in fb._ERRORS and r["error"]==read(d/"interruption.json")["error"],"unconfirmed failure")
    fb._verify(g,r,job,dict(role=r["role"],max_tokens=r["max_tokens"]))

def inspect(p,n):
    k=p["id"]
    rel=Path(k)/str(n)/"high"
    old=B/"runs"/rel/"attempt-01"
    new=B/"runs8"/rel
    pending=(k,n) in reserved
    require(old.is_dir() and pending==(old/"reserved-for-eight.json").exists(), "handoff mismatch")
    if pending:
        rec=read(old/"reserved-for-eight.json")
        require(rec["point"]==k and rec["repeat"]==n and rec["plan"]==plan["id"] and rec["task"]==p["task"]
                and len(list(old.iterdir()))==1,"nonempty reservation")
    attempts=([] if pending else [old])+sorted(new.glob("attempt-*"))
    grades=[d for d in attempts if (d/"official.json").exists()]
    if grades:
        require(len(grades)==1,"duplicate score")
        result=read(grades[0]/"official.json")
        require(result["plan"]==plan["id"] and result["task"]==p["task"] and result["score"] in (0,1),"score provenance")
        return "graded",int(result["score"])
    if not attempts:
        return "new",new/"attempt-01"
    require(len(attempts)==1 and attempts[0].name=="attempt-01","review second attempt")
    retry_ok(attempts[0],k,n)
    return "repair",new/"attempt-02"

def one(p,n,out):
    try:
        require(not g.held() and not out.exists() and inspect(p,n)[1]==out,"blocked or already dispatched")
        answer=api.backend.execute(plan,p,n,out)
        require(read(out/"injected.json")["plan_sha"]==leaves[p["id"]][n]["text_sha"],"missing injection")
        return dict(scored=True,**answer)
    except Exception as e:
        return dict(scored=False,error=redact(str(e))[:150],stack=[(Path(t.filename).name,t.lineno) for t in traceback.extract_tb(e.__traceback__)])

def go(check):
    alljobs={(p["task"],n):p for n in range(api.M) for p in pts}
    pending=dict(alljobs)
    live={};queue=[];review={};scores={}
    def update():
        busy=legacy()[tag]
        for j,p in list(pending.items()):
            if j in busy:continue
            del pending[j]
            try:
                kind,value=inspect(p,j[1])
                if kind=="graded":scores[j]=value
                else:queue.append((kind,j,value))
            except Exception as ex:
                review[j]=redact(str(ex))[:130] or type(ex).__name__
        queue.sort(key=lambda x:x[0]!="repair")
    def state(phase):
        save(B/"state8.json",dict(phase=phase,at=now(),pid=os.getpid(),plan=plan["id"],global_cap=8,
            feedback=digest,script=script_hash,waiting=len(queue),legacy=list(pending),
            running=[v[0] for v in live.values()],graded=len(scores),passed=sum(scores.values()),
            review=[[*k,v] for k,v in review.items()]))
    update()
    print(tag,"graded",len(scores),"queued",len(queue),"repair",sum(k=="repair" for k,j,d in queue),
          "legacy",len(pending),"review",review,flush=True)
    if check:return
    require(not g.held(),"hold")
    api.client.install()
    require(not g.held(),"hold")
    with cf.ThreadPoolExecutor(api.N) as pool:
        while queue or live or pending:
            if pending:update()
            if queue and len(live)<api.N and not g.held() and not (C/"PAUSE8").exists():
                lease=slot()
                if lease:
                    kind,j,d=queue.pop(0)
                    log(B/"events8.jsonl",dict(event="dispatch",task=j[0],n=j[1],path=str(d.relative_to(B)),
                        kind=kind,slot=lease.name.split("/")[-1],at=now(),feedback=digest,script=script_hash))
                    live[pool.submit(one,alljobs[j],j[1],d)]=(j,lease,d)
            state("held" if g.held() else ("paused" if (C/"PAUSE8").exists() else "running"))
            if not live:
                if g.held():return
                time.sleep(2)
                continue
            finished,_=cf.wait(live,timeout=2,return_when=cf.FIRST_COMPLETED)
            for f in finished:
                j,lease,d=live.pop(f)
                rec=f.result()
                log(B/"events8.jsonl",dict(event="end",task=j[0],n=j[1],at=now(),path=str(d.relative_to(B)),**rec))
                if rec["scored"]:scores[j]=rec["score"]
                else:review[j]=rec["error"]
                lease.close()
    state("complete" if len(scores)==len(alljobs) else "needs_review")

if __name__=="__main__":
    script_hash=sha(Path(__file__).read_bytes())
    plan,pts,leaves,fb,digest=setup()
    go("--check" in sys.argv)
