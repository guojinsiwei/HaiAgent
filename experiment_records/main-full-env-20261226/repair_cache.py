"""Concurrent with the original first pass only for failures left far behind.
After the first pass, take the same lock and reconcile against actual local tags.
No job dispatcher, credentials, image removals or non-example-host destinations."""
from pathlib import Path
import collections,fcntl,os,json,re,time,threading,subprocess as sp,sys,shutil
from concurrent.futures import ThreadPoolExecutor
from registries import ROOT as D,read,save,local,tags,sha,check
from images import RESERVE,verifyhost,inspect
import source_check

M=D/"maintenance"
LOCK=threading.RLock()
STOP=D/"STOP-IMAGES"
STATE=M/"progress.json"
def acquire(path):
    fd=path.open("a")
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        fd.close()
        return None
    return fd
def blocked():
    return STOP.exists() or (M/"PAUSE").exists() or shutil.disk_usage("/EXAMPLE_STORAGE").free<RESERVE
def recent(table):
    # Require many unattempted items on this very shard. Never race an original retry.
    status=read(D/"images/status.json")
    if status["phase"]!="staging" or time.time()-status["at"]>1900:return []
    fresh=[]
    active=set(status["active"].values())
    for k,m in table.items():
        # Legacy status.initial contains counts, not identifiers. No pending item is
        # eligible until its pull is terminal. Leave the second half to native retries.
        if status["remaining"][k] <= len(m)//2:continue
        current={v for v in active if v in m}
        if not current or current & status["failed"].keys():continue
        for t,fail in status["failed"].items():
            if t in m and t not in active and fail.get("attempt")==1:fresh.append((k,t))
    return fresh
def service():
    os.umask(0o077)
    verifyhost()
    M.mkdir(exist_ok=True)
    guard=acquire(M/"lock")
    check(guard is not None,"already active")
    table=tags()
    state=read(STATE) if STATE.exists()else dict(attempts={},pending={},recovered={})
    state.update(pid=os.getpid(),active={},started=time.time(),scope=sha(D/"scope.json"))
    check(state["scope"]=="b2b20fb9bddd3f6b2b0a20c9b72c3aeae7dc632c5e09e3111b3443adc68135ea","scope")
    work_lock=None
    pool=ThreadPoolExecutor(3)
    def publish():
        with LOCK:
            state["at"]=time.time()
            save(STATE,state)
    def progress(event):
        with LOCK:
            with (M/"events.jsonl").open("a")as f:f.write(json.dumps(dict(at=time.time(),**event))+"\n")
    def recover(k,t,fd):
        tag=table[k][t]
        kind="connection"
        status=None
        try:
            if blocked():return
            if fd is None and (k,t) not in recent(table):return
            status=inspect(tag)
            if status:return
            with LOCK:
                state["attempts"][t]=state["attempts"].get(t,0)+1
                progress(dict(kind="download",suite=k,task=t,attempt=state["attempts"][t]))
            opts=[guard.fileno()]+([fd.fileno()]if fd else [])
            try:
                r=sp.run(["docker","pull",tag],timeout=1800,stdout=sp.PIPE,stderr=sp.STDOUT,pass_fds=opts)
                low=r.stdout.lower()
                kind=next((s for s in ["no space left","manifest unknown","toomanyrequests","429","timeout","connection reset","denied","eof","unauthorized"]if s.encode()in low),"registry_failure")
            except sp.TimeoutExpired:kind="timeout"
            status=inspect(tag)
        except Exception as exc:kind=type(exc).__name__
        finally:
            with LOCK:
                state["active"].pop(t,None)
                if status:
                    state["pending"].pop(t,None)
                    state["recovered"][t]=dict(suite=k,at=time.time(),**status)
                    progress(dict(task=t,kind="present",image_id=status["image_id"]))
                elif not blocked():
                    n=state["attempts"].get(t,0)
                    delay=1800 if kind in ("429","toomanyrequests") else min(3600,120*2**min(n,5))
                    state["pending"][t]=dict(kind=kind,after=time.time()+delay)
                    progress(dict(task=t,kind=kind))
                publish()
    futures=[]
    next_audit=0
    next_build=0
    passes=0
    while True:
        try:
            futures=[f for f in futures if not f.done()]
            if blocked():
                state["phase"]="paused"
                publish()
                if not futures:break
                time.sleep(10)
                continue
            active=read(D/"images/status.json")
            if work_lock is None and not futures:
                work_lock=acquire(D/"images/lock")
            independently=work_lock is not None
            here=local()
            missing={(k,t)for k,m in table.items()for t,tag in m.items()if tag not in here}
            with LOCK:
                state["phase"]="reconcile" if independently else "early_retries"
                state["remaining"]={k:sum(b==k for b,t in missing)for k in table}
                state["unresolved_original"]=sum(t in active["failed"]for k,t in missing)
                for t in list(state["pending"]):
                    if not any(t==r for k,r in missing):state["pending"].pop(t,None)
            runtime=read(D/"verified/runtime-status.json")
            if time.time()>=next_build and len(table["sweverified"])-state["remaining"]["sweverified"]>len(list((D/"verified/runtime").glob("*.json"))):
                test=acquire(D/"verified/runtime.lock")
                if test:
                    test.close()
                    passes+=1
                    with (M/("layers-"+str(time.time_ns())+".log")).open("xb")as stream:
                        sp.run([sys.executable,"-B","verified_runtime.py"],cwd=D,stdout=stream,stderr=sp.STDOUT,timeout=5400)
                    next_build=time.time()+240
            if time.time()>=next_audit or not missing:
                result=source_check.run()
                state["sources"]=result
                state["runtime_receipts"]=len(list((D/"verified/runtime").glob("*.json")))
                next_audit=time.time()+150
            limit=3 if independently else 2
            candidates=sorted(missing) if independently else recent(table)
            with LOCK:
                for k,t in candidates:
                    if len(futures)>=limit or blocked():break
                    if (k,t)not in missing or t in state["active"]:continue
                    if state["attempts"].get(t,0)>=(6 if independently else 2):continue
                    if state["pending"].get(t,{}).get("after",0)>time.time():continue
                    state["active"][t]=dict(suite=k,since=time.time())
                    futures.append(pool.submit(recover,k,t,work_lock))
                publish()
            if independently and not futures and not any(state["attempts"].get(t,0)<6 for k,t in missing):
                if not missing and state["sources"]["checked"]<500 and passes<4:
                    time.sleep(90)
                    continue
                state["phase"]="review" if missing or state["sources"]["checked"]<500 else "finished"
                publish()
                sp.run([sys.executable,"-B","inventory.py","--audit"],cwd=D,timeout=300,check=True)
                break
            state.pop("service_error",None)
            time.sleep(45 if futures or independently else 100)
        except Exception as err:
            state["service_error"]=type(err).__name__+" "+str(err)[:120]
            publish()
            progress(dict(kind="service_error",reason=type(err).__name__))
            time.sleep(90)
    pool.shutdown()
if __name__=="__main__":service()
