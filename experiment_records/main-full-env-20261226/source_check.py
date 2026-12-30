"""Match the actual checkout to the official tree. A packaging commit can change HEAD."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import os, subprocess as sp, time, re, fcntl, json
from registries import ROOT,B,read,sha,check,save,local,tags
from images import verifyhost
V=ROOT/"verified"
CHECKS=V/"tree-checks"
REGEX=r"[0-9a-f]{40}"
def baseline():
    root=B/"main-five-env-20261226"
    check(sha(root/"catalog.json")=="e4b2fe3c71fdc0e83992227664dde2fc3896b365c3447b6b7eee71c8362cbf50","prior suite")
    previous={}
    for r in read(root/"catalog.json")["rows"]:
        if r["row"]["benchmark"]!="sweverified":continue
        p=root/r["receipt"]
        check(sha(p)==r["control_sha256"],"receipt")
        x=read(p)
        path=root/x["audit"]/"checkout.json"
        check(sha(path)==x["files"]["checkout.json"],"checkout")
        previous[r["row"]["task"]]=read(path)
    check(len(previous)==15,"prior checks")
    return previous
def packaged(r,base):
    # Compare blob IDs, file types and modes, accepting only the identified packaging changes.
    args=["docker","run","--rm","--pull=never","--network=none","--read-only","--cap-drop=ALL",
          "--security-opt=no-new-privileges","--cpus=1","--memory=768m","--pids-limit=48",
          "--entrypoint","git",r["image_id"]]
    def git(*options):
        return sp.check_output([*args,*options],timeout=90,stderr=sp.DEVNULL)
    check(git("rev-parse","HEAD^").strip().decode()==base,"not a single packaging commit")
    diff=git("diff-tree","--no-renames","-r","--no-commit-id","--no-abbrev","-z",base,"HEAD","--").split(b"\0")
    check(len(diff)%2==1 and not diff[-1],"diff format")
    modes=deps=0
    for info,filename in zip(diff[::2],diff[1::2]):
        before,after,a,b,status=info.split()
        check(status==b"M" and before in (b":100644",b":100755") and after in (b"100644",b"100755"),"file type")
        modes+=before[1:]!=after
        if a==b:continue
        check(filename==b"pyproject.toml" and r["task"].startswith("astropy__astropy-"),"source change")
        left=git("show",base+":pyproject.toml")
        right=git("show","HEAD:pyproject.toml")
        check(left.count(b'requires = ["setuptools",')==1 and left.replace(b'requires = ["setuptools",',b'requires = ["setuptools==68.0.0",')==right,"config change")
        deps+=1
    check(modes or deps,"unknown diff")
    return dict(mode_changes=modes,astropy_setuptools_pin=bool(deps))
def check_task(t,here,catalog,meta,old):
    r=read(V/"runtime"/(t+".json"))
    check(r["task"]==t and here.get(catalog[t])==r["base"] and here.get(r["tag"])==r["image_id"],"tag drift")
    config=V/"tasks"/t/"tests/config.json"
    check(sha(config)==meta[t]["tests/config.json"],"config drift")
    c=read(config)
    base=c["base_commit"]
    check(c["instance_id"]==t and re.fullmatch(REGEX,base),"base")
    path=CHECKS/(t+".json")
    if path.exists():
        m=read(path)
        check(m["task"]==t and m["base_commit"]==base and m["image_id"]==r["image_id"] and
              m["head"]==r["head"] and (m["tree"]==m["base_tree"] or m.get("packaging")) and m["verified"],"proof drift")
        return
    # Only a fixed read-only Git query. No tests, source contents, remotes or credentials go to an agent.
    cmd=["docker","run","--rm","--pull=never","--network=none","--read-only","--cap-drop=ALL",
         "--security-opt=no-new-privileges","--cpus=1","--memory=768m","--pids-limit=48",
         "-e","GIT_OPTIONAL_LOCKS=0","-e","GIT_CONFIG_NOSYSTEM=1","--entrypoint","/bin/sh",r["image_id"],
         "-ec",'test "$PWD" = /testbed; git rev-parse --verify HEAD; git rev-parse --verify HEAD^{tree}; '
         'git rev-parse --verify "$1^{tree}"; git -c core.fsmonitor=false diff --no-ext-diff --quiet HEAD --',
         "inspect",base]
    p=sp.run(cmd,text=True,capture_output=True,timeout=100)
    check(p.returncode==0,"git inspection rc="+str(p.returncode))
    head,tree,want=p.stdout.splitlines()
    check(re.fullmatch(REGEX,tree) and re.fullmatch(REGEX,want) and head==r["head"],"tree mismatch")
    packaging=packaged(r,base) if tree!=want else None
    if t in old:
        prior=old[t]
        check(prior["image"]==r["image_id"] and prior["commit"]==head and prior["tree"]==tree,"prior mismatch")
    save(path,dict(task=t,image_id=r["image_id"],head=head,base_commit=base,tree=tree,base_tree=want,
                   verified=True,packaging=packaging,at=time.time(),prior=t in old,model_requests=0))
def run():
    verifyhost()
    os.umask(0o077)
    CHECKS.mkdir(exist_ok=True)
    with (V/"source-check.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        catalog=tags()["sweverified"]
        check(sha(V/"sha256.json")=="db0f179084c6985ea6b6802a2c877a18cd7103aedc5a06f1f36f913eacf7228e","registry")
        meta=read(V/"sha256.json")
        prior=baseline()
        tasks=sorted(t for t in catalog if (V/"runtime"/(t+".json")).is_file())
        here=local()
        def one(t):
            if (ROOT/"STOP-IMAGES").exists():return t,"stop"
            try:check_task(t,here,catalog,meta,prior)
            except Exception as e:return t,str(e)[:130]
            return t,None
        with ThreadPoolExecutor(3) as pool:bad={t:x for t,x in pool.map(one,tasks)if x}
        summary=dict(at=time.time(),available=len(tasks),checked=len(tasks)-len(bad),
                     historical=sum(k in prior and k not in bad for k in tasks),failed=bad,model_requests=0)
        save(CHECKS/"status.json",summary)
        return summary
if __name__=="__main__":
    s=run()
    print(s["available"],s["checked"],s["historical"],str(s["failed"])[:280])
