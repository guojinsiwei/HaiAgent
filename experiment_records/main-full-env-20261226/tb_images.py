"""Validate old TB aliases against upstream tags. Do not run containers."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import fcntl, os, re, shutil, threading, time, tomllib
from registries import ROOT, sha, read, save, check, local
from tb21_assets import D, records, INDEX_ONLY, REVIEW
from images import verifyhost, RESERVE, inspect
import subprocess as sp

def main():
    os.umask(0o077)
    verifyhost()
    lock=(D/"images.lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    db,files=records()
    init=local()
    plan={}
    for t in sorted(set(db)-INDEX_ONLY-REVIEW):
        path=D/"tasks"/t/"task.toml"
        if not path.exists():continue
        data=path.read_bytes()
        import hashlib
        check(hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()==files[t]["task.toml"]["sha"],t)
        tag=tomllib.loads(data.decode())["environment"].get("docker_image","")
        check(re.fullmatch("alexgshaw/"+re.escape(t)+":[0-9]{8}",tag),t)
        if tag not in init:plan[t]=tag
    aliases={x["task"]:x.get("image_id")for x in read(D/"tasks.json")}
    state={"initial_missing":len(plan),"pid":os.getpid(),"active":[],"completed":{},"failed":{}}
    write=threading.Lock()
    def publish():
        save(D/"images.json",dict(state,at=time.time()))
    def worker(task):
        tag=plan[task]
        if (ROOT/"STOP-IMAGES").exists() or shutil.disk_usage("/EXAMPLE_STORAGE").free<RESERVE:return
        with write:
            state["active"].append(task)
            publish()
        error=""
        try:
            item=inspect(tag)
            if not item:
                p=sp.run(["docker","pull",tag],capture_output=True,timeout=1800)
                item=inspect(tag)
                if not item:
                    error=next((s for s in ["429","toomanyrequests","manifest unknown","timeout","not found","denied","EOF"]if s in str(p.stderr)),"registry_error")
        except Exception as e:
            item=None
            error=type(e).__name__
        with write:
            state["active"].remove(task)
            if item:
                state["completed"][task]=dict(image_id=item["image_id"],matched_prior_alias=
                     (aliases[task]==item["image_id"] if aliases.get(task) else None))
            else:state["failed"][task]=error
            publish()
    with ThreadPoolExecutor(2)as pool:list(pool.map(worker,sorted(plan,key=lambda t:bool(aliases.get(t)),reverse=True)))
    state["finished"]=True
    publish()
if __name__=="__main__":main()
