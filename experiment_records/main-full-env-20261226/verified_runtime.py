"""Reproduce the fixed offline SWE-Verified overlay, always from an existing official base."""
import os, shutil, subprocess as sp, time, fcntl, json, sys, re
from registries import ROOT as D, B, read, tags, check, sha, local, save
from images import verifyhost, RESERVE
from inventory import live

V=D/"verified"
P=V/"runtime"
CTX=V/"context"
UV_SHA="04e7399b45054f5ae4239ed60cd579311daafdd8d43e0e6ac01003436f19eaac"
def docker(*args,stdin=None,timeout=90):
    r=sp.run(["docker",*args],input=stdin,capture_output=True,text=True,timeout=timeout)
    if r.returncode:raise RuntimeError((r.stderr or r.stdout)[-360:])
    return r.stdout.strip()
def build(t,src,base,here,known):
    f=P/(t+".json")
    if f.is_file():
        old=read(f)
        check(old["base"]==base and here.get(old["tag"])==old["image_id"],"image drift")
        return
    spec=(V/"tasks"/t/"environment/Dockerfile").read_text()
    check([l.strip()for l in spec.splitlines() if l.strip() and not l.startswith("#")]==[
        "FROM "+src,"WORKDIR /testbed","RUN curl -LsSf https://astral.sh/uv/0.7.13/install.sh | sh","RUN mkdir -p /logs"],"recipe")
    label=t.replace("__","-").lower()
    olds=[k for k in ("swev25-frozen.local/"+label+":20261207","swev35-frozen.local/"+label+":20261208") if k in here]
    prev=known.get(t)
    if prev:
        check(any(here[a]==prev for a in olds),"legacy tag missing")
        olds=[a for a in olds if here[a]==prev]
    tag=olds[0] if olds else "main-five-sv.local/"+label+":"+base[7:23]
    if tag not in here:
        check(docker("image","inspect","--format","{{.Id}}",src)==base,"changed base")
        check(sorted(p.name for p in CTX.iterdir())==["uv"] and sha(CTX/"uv")==UV_SHA,"build context")
        spec="FROM "+src+"\nWORKDIR /testbed\nCOPY --chmod=755 uv /root/.local/bin/uv\nRUN mkdir -p /logs\n"
        docker("build","--pull=false","--network=none","--file","-","--tag",tag,str(CTX),stdin=spec,timeout=300)
    raw,wrapped=json.loads(docker("image","inspect",src,tag))
    layers=raw["RootFS"]["Layers"]
    check(raw["Id"]==base and wrapped["RootFS"]["Layers"][:len(layers)]==layers,"wrong base")
    check(wrapped["Config"]["WorkingDir"].rstrip("/")=="/testbed","workdir")
    script=('set -e; test -d /logs; test "$PWD" = /testbed; test -x /root/.local/bin/uv; '
            'sha256sum /root/.local/bin/uv; git -c safe.directory=/testbed rev-parse HEAD')
    result=docker("run","--pull=never","--network=none","--read-only","--rm","--cap-drop=ALL",
                  "--security-opt=no-new-privileges","--pids-limit=32","--memory=768m","--cpus=1",
                  "--entrypoint","/bin/sh",wrapped["Id"],"-ec",script)
    lines=result.splitlines()
    check(lines[0].split()[0]==UV_SHA and re.fullmatch("[a-f0-9]{40}",lines[-1]),"runtime probe")
    save(f,dict(task=t,tag=tag,base=base,image_id=wrapped["Id"],reused=bool(olds),uv=UV_SHA,
                head=lines[-1],model_requests=0,probed_at=time.time()))
def main():
    verifyhost()
    os.umask(0o077)
    lock=(V/"runtime.lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    P.mkdir(exist_ok=True)
    CTX.mkdir(exist_ok=True)
    src=B/"swev-fourway-25-1207-data/uv"
    check(sha(src)==UV_SHA,"history uv")
    if not (CTX/"uv").exists():shutil.copyfile(src,CTX/"uv")
    check(sha(CTX/"uv")==UV_SHA,"uv")
    catalog=tags()["sweverified"]
    known={r["row"]["task"]:r["row"]["image_id"] for r in read(B/"main-five-env-20261226/catalog.json")["rows"]
           if r["row"]["benchmark"]=="sweverified"}
    fail={}
    available=set()
    def record(active):
        save(V/"runtime-status.json",dict(pid=os.getpid(),available=len(available),at=time.time(),
             active=active,failed=fail,checked=len(list(P.glob("*.json")))))
    while True:
        here=local()
        available={k for k,v in catalog.items() if v in here}
        for task in sorted(available,key=lambda k:(k not in known,k)):
            if (D/"STOP-IMAGES").exists() or shutil.disk_usage("/EXAMPLE_STORAGE").free<RESERVE:
                record(None)
                return
            if task in fail:continue
            try:
                if not (P/(task+".json")).exists():record(task)
                build(task,catalog[task],here[catalog[task]],here,known)
            except Exception as e:
                fail[task]=str(e)[:380]
                record(None)
                if len(fail)>=3:return
        record(None)
        if "--follow-cache" not in sys.argv or not live(D/"images/status.json")["running"] or len(available)==500:return
        time.sleep(80)
if __name__=="__main__":main()
