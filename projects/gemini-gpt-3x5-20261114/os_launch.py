"""Start one isolated OSWorld test worker with a verified host CPU lease."""
from pathlib import Path
import fcntl
import hashlib
import json
import os
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
BASE=Path("/mnt/data3/surf3/osworld-migration-20261112")
WG=BASE/"webgames-53-20261114"
sys.path.insert(0,str(BASE/"deploy"))
from surf_host_capacity import gate, inventory
family,method,tid=sys.argv[1:]
assert [family,"os2",method,tid] in json.loads((ROOT/"surf3.json").read_text())["tasks"]
hostroot=BASE/"home/osworld-v2-batch-20261111"
logical="/share/home/surf3/osworld-v2-batch-20261111"
runtime=logical+"/receipts/deploy-Ahmh9dB3/venv/bin/python"
key=hashlib.sha256((ROOT.name+family+method+tid).encode()).hexdigest()
out=ROOT/"runs"/family/"os2"/method/tid
with gate():
    slots,web=inventory()
    for i in range(35,-1,-1):
        if i in slots:
            continue
        h=(WG/f"capacity-{i}.lock").open("a")
        try:
            fcntl.flock(h,fcntl.LOCK_EX|fcntl.LOCK_NB)
            break
        except BlockingIOError:
            h.close()
    else:
        raise RuntimeError("No shared capacity available")
    if len(slots)+web>=36:
        raise RuntimeError("Host at capacity")
    out.mkdir(parents=True,exist_ok=False)
    (ROOT/"control").mkdir(exist_ok=True)
    args=["docker","run","--rm","--init","--name","relay-os-"+key[:16],
          "--label","io.surf3.osworld=migration-20261112","--label",f"io.surf3.osworld.slot={i}",
          "--cpuset-cpus",(BASE/"deploy/cpu-slots.txt").read_text().splitlines()[i],
          "--memory","10g","--pids-limit","512","--cap-drop","ALL","--security-opt","no-new-privileges",
          "--user",f"{os.getuid()}:{os.getgid()}","--group-add",str(Path("/dev/kvm").stat().st_gid),"--device","/dev/kvm"]
    def mount(src,dst,ro=True):
        args.extend(["--mount",f"type=bind,src={src},dst={dst}"+(",readonly" if ro else "")])
    mount(hostroot,logical)
    args.extend(["--tmpfs",logical+"/secrets:ro,noexec,nosuid,size=4k"])
    mount(hostroot/"runtime-inputs/vm","/vm")
    mount(out,"/output",False)
    mount(ROOT/"control","/new-campaign",False)
    mount(ROOT/"relay.py","/runner/relay.py")
    mount(ROOT/"relay-network","/runner/relay-network")
    mount(ROOT/"os_case.py","/runner/os_case.py")
    mount(BASE/"deploy/boot-entry.py","/runner/native-boot.py")
    mount(ROOT/"private"/family,"/runner/private/"+family)
    mount(BASE/"miniwob125-20261113/frozen","/frozen")
    mount(BASE/"deploy/candidate_action_runtime.py","/runner/candidate_action_runtime.py")
    mount(BASE/"sockets","/run/surf3-osworld")
    if method=="adas":
        mount(ROOT/"sockets","/run/relay-candidate")
    args.extend(["--workdir",logical+"/source/OSWorld-V2-2026.08.08"])
    case_home=out/"home"
    case_home.mkdir(mode=0o700)
    mount(case_home,"/case-home",False)
    for name,value in dict(HOME="/case-home",SURF3_MODERN_RUNTIME="1",SURF3_LOCAL_JOB_ID="local-"+key,
        SURF3_METHOD=method.replace("-","_"),SURF3_SANDBOX_SOCKET=("/run/relay-candidate/" if method=="adas" else "/run/surf3-osworld/")+method+".sock",
        PATH=logical+"/software/runtime-bin:"+logical+"/software/py312/bin:/usr/local/bin:/usr/bin:/bin",
        LD_LIBRARY_PATH=logical+"/receipts/deploy-gjkRUJdf/syslib",WEBSITE_HOST_SUFFIX="site.hku.icu",
        OSWORLD_FILE_BASE_URL=logical+"/inputs/assets",OPENBLAS_NUM_THREADS="1").items():
        args.extend(["--env",name+"="+value])
    args.extend(["surf3-osworld-runtime:20261112",runtime,"-Bu","/runner/os_case.py",family,method,tid])
    with (out/"worker.log").open("ab") as log:
        proc=subprocess.Popen(args,stdout=log,stderr=log)
proc.wait()
sys.exit(proc.returncode)
