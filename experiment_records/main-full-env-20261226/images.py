"""Resumable example-host-only offline cache. Never executes images or modifies existing tags."""
import contextlib, fcntl, hashlib, itertools, os, re, shutil, socket, subprocess as sp, threading, time
from concurrent.futures import ThreadPoolExecutor
from registries import ROOT, local, tags, save, read, check
DIR=ROOT/"images"
LOCK=threading.RLock()
RESERVE=700*1024**3
def verifyhost():
    check(socket.gethostname()=="l20-G8600-V7" and ROOT.as_posix()=="/EXAMPLE_WORKSPACE/main-full-env-20261226","example-host only")
    check(not os.environ.get("DOCKER_HOST") and not os.environ.get("DOCKER_CONTEXT"),"override")
    check(sp.check_output(["docker","context","show"],text=True).strip()=="default","context")
    check(sp.check_output(["docker","info","--format","{{.DockerRootDir}}"],text=True).strip()=="/EXAMPLE_STORAGE/docker/lib","data disk")

def inspect(tag):
    r=sp.run(["docker","image","inspect",tag,"--format","{{json .Id}} {{.Os}} {{.Architecture}} {{json .RepoDigests}}"],capture_output=True,text=True,timeout=60)
    if r.returncode:
        check("no such" in r.stderr.lower(),"daemon")
        return None
    ident,osname,arch,digests=r.stdout.strip().split(" ",3)
    check(osname=="linux" and arch=="amd64" and re.fullmatch(r'"sha256:[a-f0-9]{64}"',ident),"platform")
    return dict(image_id=ident.strip('"'),repo_digests=digests)

def main():
    os.umask(0o077)
    verifyhost()
    DIR.mkdir(exist_ok=True)
    lock=(DIR/"lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    tables=tags()
    exist=local()
    active={}
    errors={}
    initial={s:[k for k,v in t.items()if v in exist]for s,t in tables.items()}
    done={s:set(initial[s])for s in tables}
    started=time.time()
    def halt():
        if (ROOT/"STOP-IMAGES").exists():return "stop_requested"
        if shutil.disk_usage("/EXAMPLE_STORAGE").free<RESERVE:return "space_reserve"
        return ""
    def status(stage):
        with LOCK:
            save(DIR/"status.json",dict(phase=stage,pid=os.getpid(),initial={s:len(a) for s,a in initial.items()},
                since=started,at=time.time(),free_gib=round(shutil.disk_usage("/EXAMPLE_STORAGE").free/2**30),
                active=dict(active),available={s:len(a)for s,a in done.items()},failed=dict(errors),
                remaining={s:len(tables[s])-len(done[s]) for s in tables}))
    def pull(s,task):
        tag=tables[s][task]
        out=DIR/s
        out.mkdir(exist_ok=True)
        f=out/(task+".json")
        found=inspect(tag)
        code=None
        if not found:
            try:
                run=sp.run(["docker","pull",tag],stdout=sp.PIPE,stderr=sp.STDOUT,timeout=1800)
                code=run.returncode
                raw=run.stdout.lower()
                kind=next((s.decode() for s in (b"toomanyrequests",b"429",b"unauthorized",b"no space left",b"manifest unknown",b"timeout",b"denied",b"eof",b"connection reset") if s in raw),"registry_error")
            except sp.TimeoutExpired:
                code=124
                kind="pull_timeout"
            found=inspect(tag)
            if not found:return kind
        if f.exists():
            check(read(f)["image_id"]==found["image_id"],"changed image")
        else:
            save(f,dict(task=task,tag=tag,at=time.time(),pull_exit=code,**found))
        return None
    def worker(s,q,num):
        wid=s+str(num)
        streak=0
        for trial in (1,2):
            retry=[]
            for task in q:
                if halt():return
                with LOCK:
                    active[wid]=task
                    status("staging")
                try:err=pull(s,task)
                except Exception as e:err=type(e).__name__
                with LOCK:
                    active.pop(wid,None)
                    if err:
                        streak+=1
                        errors[task]=dict(kind=err,attempt=trial)
                        retry.append(task)
                    else:
                        done[s].add(task)
                        errors.pop(task,None)
                        streak=0
                    status("staging")
                if err in ("toomanyrequests","429"):time.sleep(300)
                if streak>=5:
                    time.sleep(180)
                    streak=0
            if not retry or trial==2:return
            q=retry
            time.sleep(45)
    status("staging")
    with ThreadPoolExecutor(4) as pool:
        futures=[]
        for s,m in tables.items():
            missing=sorted(set(m)-done[s])
            # Keep the two independent pull probes at the back of the queue.
            missing.sort(key=lambda n:n.startswith(("astropy__astropy-12907","instance_qutebrowser__qutebrowser-01d1d14")))
            for i in range(2):
                futures.append(pool.submit(worker,s,missing[i::2],i))
        for f in futures:f.result()
    status(halt() or ("partial" if errors else "complete"))
if __name__=="__main__":main()
