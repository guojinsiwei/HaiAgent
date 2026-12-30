"""Read-only with respect to Docker, registries, historical runs and model providers."""
import collections, csv, datetime, fcntl, hashlib, io, json, os, shutil, sys, time
from pathlib import Path
from registries import ROOT as D,B,check,local,read,save,sha,tags
from tb21_assets import records,images,INDEX_ONLY,REVIEW

EXPECTED={"appworld":585,"tb21":89,"sweverified":500,"swepro":642,"longcli":20}
OLD=B/"main-five-env-20261226"
def audit():
    # Inputs and grader materials are separate from per-image status.
    sv=read(D/"verified/sha256.json")
    pro=read(D/"pro.json")["files"]
    official=tags()
    for k,root,materials in (("sweverified","verified",sv),("swepro","swepro",pro)):
        check(set(materials)==set(official[k]),k)
        for t,items in materials.items():
            folder=D/root/"tasks"/t
            check(not (folder/"solution").exists() and "instruction.md" in items and "tests/test.sh"in items,t)
            for name,h in items.items():
                f=folder/name
                check(f.resolve().is_relative_to(folder) and sha(f)==h,str(f))
    db,tb=records()
    check({r["task"]for r in read(D/"tb21/tasks.json")}==set(db),"tb21 coverage")
    for t in sorted(set(db)-INDEX_ONLY-REVIEW):
        for name,k in tb[t].items():
            f=D/"tb21/tasks"/t/name
            content=f.read_bytes()
            check(hashlib.sha1(b"blob "+str(len(content)).encode()+b"\0"+content).hexdigest()==k["sha"],str(f))
    apps=read(D/"appworld/inventory.json")
    check(sha(D/"appworld/tasks.json")==apps["tasks_sha256"],"worlds")
    for split in ("test_normal","test_challenge"):
        proof=read(D/"appworld"/(split+"-empty.json"))
        check(proof["model_requests"]==0 and proof["split"]==split,split)
        check(all(sha(D/"appworld"/proof["audit"]/k)==h for k,h in proof["checks"].items()),"appworld control bytes")
    for row in read(D/"longcli/tasks.json"):
        path=D/"longcli"/row["public"]
        grade=D/"longcli"/row["grader"]
        check((path/"EVO_TASK.md").exists() and not (path/"tests").exists() and (grade/"tests/p2p.py").exists()
              and (grade/"tests/f2p.py").exists(),row["task"])
    print("Verified full material hashes for SWE and TB payloads, both AppWorld controls and LongCLI boundaries.",flush=True)
def atomic(name,s):
    p=D/name
    tmp=p.with_suffix(".new")
    tmp.write_bytes(s)
    os.replace(tmp,p)
def live(f):
    if not f.is_file():return dict(running=False)
    status=read(f)
    proc=Path("/proc")/str(status["pid"])
    try:
        cmd=proc.joinpath("cmdline").read_bytes().split(b"\0")
        expected={"images/status.json":b"images.py","tb21/images.json":b"tb_images.py",
                  "verified/runtime-status.json":b"verified_runtime.py","maintenance/progress.json":b"repair_cache.py"}
        running=proc.joinpath("cwd").resolve()==D and expected[str(f.relative_to(D))] in cmd
    except OSError:running=False
    slots=status.get("active")
    return dict(running=running,active=(len(slots) if isinstance(slots,(dict,list)) else int(bool(slots))) if running else 0,
                failed=len(status.get("failed",status.get("pending",{}))),last_change=status["at"],pid=status["pid"])
def snapshot():
    check(sha(OLD/"catalog.json")=="e4b2fe3c71fdc0e83992227664dde2fc3896b365c3447b6b7eee71c8362cbf50","prior receipts")
    hist={x["row"]["id"]:x["row"]["image_id"]for x in read(OLD/"catalog.json")["rows"]}
    proofs={p.stem for p in (D/"verified/runtime").glob("*.json")}
    here=local()
    rows=[]
    def add(k,t,split,tag="",review="",data="checked",alias="",source=""):
        i=k+":"+t
        image=here.get(tag,"")
        state=("present" if image else ("alias_unverified" if alias else "missing")) if tag else "not_staged"
        runtime=image
        origin=""
        if k=="sweverified":
            runtime=""
            proof=D/"verified/runtime"/(t+".json")
            if t in proofs:
                x=read(proof)
                f=D/"verified/tree-checks"/(t+".json")
                if x["base"]!=image or x["image_id"]!=here.get(x["tag"]) or x["model_requests"]!=0:
                    review="image drift"
                elif f.is_file():
                    y=read(f)
                    if y["image_id"]==x["image_id"] and y["head"]==x["head"] and y["verified"] and y["task"]==t:
                        runtime=x["image_id"]
                        detail=y.get("packaging") or {}
                        origin=("identical" if y["tree"]==y["base_tree"] else
                                ("pinned_setuptools" if detail.get("astropy_setuptools_pin") else "mode_only"))
                    else:review="source proof mismatch"
                else:origin="awaiting_check"
        rows.append(dict(id=i,benchmark=k,split=split,task=t,material=data,
                    image_state=state,image_id=image,tag=tag,runtime_id=runtime,review=review or "",
                    prior_control=i in hist,prior_same_image=i in hist and hist[i]==runtime,
                    revision=source,verified_source=origin))
    world=read(D/"appworld/inventory.json")
    for row in read(D/"appworld/tasks.json"):
        check(here.get(world["tag"])==row["image_id"],"world image")
        add("appworld",row["task"],row["sourceSplit"],world["tag"],source=world["version"])
    for row in read(D/"longcli/tasks.json"):
        check(here.get(row["image_tag"])==row["image_id"],row["task"])
        add("longcli",row["task"],"full",row["image_tag"],row["review"],source=row["revision"])
    tb=read(D/"tb21/status.json")
    for row in images(read(D/"tb21/tasks.json"),here):
        state=row["state"]
        tag=row.get("tag","")
        note={"metadata_only":"not staged (restricted scope)","review":"review before staging","pending":"fetch pending"}.get(state,"")
        if row.get("alias_disagrees"):note="retired alias differs from matched upstream tag"
        if row["task"]=="query-optimize":note="use historical verifier timeout override only"
        add("tb21",row["task"],"2.1",tag,note,state,row.get("image_id",""),tb["revision"])
    for k,values in tags().items():
        src="verified" if k=="sweverified"else "swepro"
        status=read(D/src/"status.json")
        ready=set(status["ready_ids"])
        for t,tag in values.items():
            add(k,t,"test" if src=="verified"else "v2-public-test",tag,data="checked" if t in ready else "pending",source=status["revision"])
    rows.sort(key=lambda r:r["id"])
    check(collections.Counter(r["benchmark"] for r in rows)==EXPECTED and len(set(r["id"] for r in rows))==sum(EXPECTED.values()),"total")
    check(collections.Counter(r["split"]for r in rows if r["benchmark"]=="appworld")=={"test_normal":168,"test_challenge":417},"splits")
    check(hist.keys()<={r["id"]for r in rows},"history")
    scope=[{k:r[k]for k in ("benchmark","split","task","revision")}for r in rows]
    if not (D/"scope.json").exists():save(D/"scope.json",scope)
    check(scope==read(D/"scope.json"),"benchmark drift")
    counts={}
    for k in EXPECTED:
        part=[r for r in rows if r["benchmark"]==k]
        counts[k]=dict(tasks=len(part),materials=sum(r["material"]=="checked" for r in part),
              images=sum(r["image_state"]=="present"for r in part),alias=sum(r["image_state"]=="alias_unverified"for r in part),
              metadata=sum(r["image_state"]=="not_staged"for r in part),
              with_runtime_image=sum(bool(r["runtime_id"])for r in part),
              prior_checks=sum(r["prior_control"]for r in part),same_image=sum(r["prior_same_image"]for r in part))
    buf=io.StringIO(newline="")
    w=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    atomic("coverage.csv",buf.getvalue().encode())
    queues=dict(swe=live(D/"images/status.json"),tb=live(D/"tb21/images.json"),
                sv_layer=live(D/"verified/runtime-status.json"),maintenance=live(D/"maintenance/progress.json"))
    for key,status_file,benches in (("tb",D/"tb21/images.json",{"tb21"}),("swe",D/"images/status.json",{"sweverified","swepro"}),
                                      ("maintenance",D/"maintenance/progress.json",{"sweverified","swepro"})):
        if not status_file.is_file():continue
        orig=read(status_file)
        missing={r["task"]for r in rows if r["benchmark"] in benches and r["image_state"]!="present"}
        records=orig.get("failed",orig.get("pending",{}))
        queues[key]["failed"]=len(missing.intersection(records))
        queues[key]["recovered"]=len(set(records)-missing)
        if key=="maintenance":queues[key]["phase"]=orig["phase"]
    out=dict(at=datetime.datetime.now().astimezone().isoformat(timespec="seconds"),total=len(rows),counts=counts,
             host="example-host",model_requests=0,formal_run=False,queues=queues,
             scope_sha256=sha(D/"scope.json"),coverage_sha256=sha(D/"coverage.csv"),
             docker_free_gib=int(shutil.disk_usage("/EXAMPLE_STORAGE").free/(2**30)))
    save(D/"summary.json",out)
    return out
if __name__=="__main__":
    os.umask(0o077)
    if "--audit" in sys.argv:audit()
    watch="--follow-cache" in sys.argv
    if watch:
        lock=(D/"follow.lock").open("a")
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    while True:
        with (D/"catalog.lock").open("a") as f:
            fcntl.flock(f,fcntl.LOCK_EX)
            q=snapshot()
        if not watch:
            print(q["at"],q["total"],q["counts"],q["queues"])
            break
        if not any(x["running"] for x in q["queues"].values()):break
        time.sleep(120)
