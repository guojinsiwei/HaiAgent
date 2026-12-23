"""Run a fresh native DSH session at a verified SWE snapshot on surf3.

The public issue enters over stdin. Transcripts and credentials never become
repository files. Only the trusted local gateway handles provider access.
"""
from collections import Counter
from contextlib import nullcontext
from settings200 import TEMPS, CFG
from pathlib import Path
import json
import os
import re
import subprocess
import sys
import time

from env_swe import FLAGS, CLEAN, docker
from roll_seal import Fork, ITEMS, require
from wire import ROOT, now, read, save, serial, sha

HERE = Path(__file__).resolve().parent
OLD = ROOT / "rollout-single-1214-20261222"
EAD = ROOT.parent / "ead-v4-dsh-deepseek-25-20261220"
V = ROOT.parent / "dv4-original-25-20261219/runtime-d5ce0fbb36ecb30ca80a"
V4 = "d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea"
UID = f"{os.getuid()}:{os.getgid()}"
OLD_ID = "43fca202ef3769dc0599df53f458eeeaaf10c007e468dc52b3eb8d247b6780be"
EAD_ID = "c69b709528b4a4bb2e739b4a24426818b181a0232a84262b95da4db862a8ff3c"


def pins():
    p = read(EAD/"campaign.json")["plan"]
    require(sha(serial(p)) == EAD_ID and p["assets"] == str(V) and p["v4"] == V4, "EAD plan drift")
    files = {f.name:sha(f.read_bytes()) for f in (V/"native").glob("*.mjs")}
    require(len(files) == 45 and sha(serial(files)) == V4, "Delta v4 drift")
    require(sha((V/"assets/kz/node_modules/@deepseek-ai/dsh/package.json").read_bytes()) ==
            "0a85203e3e907dd2e3bec34324a2494758ca6cdee234b07090a7c8df0b11acac", "DSH drift")
    for f in (V/"delta2_evo/deployment/reviewer.py", V/"assets/kz/config/common.patch.yml",
              EAD/"support/review-client.mjs", EAD/"route.yml"):
        require(sha(f.read_bytes()) == p["files"][str(f)], "runtime drift "+f.name)
    plan = read(OLD/"design.json")
    require(plan["id"] == OLD_ID == sha(serial({k:v for k,v in plan.items() if k!="id"})), "point plan drift")
    return plan


DESIGN = pins()
sys.path.append(str(V))
from delta2_evo.deployment import reviewer as checks
from delta2_evo.datasets.host import bind
require(Path(checks.__file__).resolve() == V/"delta2_evo/deployment/reviewer.py", "wrong reviewer")

# Historical reviewer resolves its node bind relative to cwd. Keep the original
# implementation and supply an absolute asset path without changing cwd.
def review_bind(src, dst, read_only=True):
    require(dst == "/opt/node" and read_only, "reviewer mount drift")
    return bind(V/"assets/node", dst)

checks.bind = review_bind


def mounts(device, ipc):
    paths = [(V/"assets/node","/opt/node"), (V/"assets/kz/node_modules","/opt/node_modules"),
             (V/"assets/kz/config/common.patch.yml","/opt/common.yml"),
             (EAD/"support","/opt/delta2_evo/host"),(V/"native","/opt/delta2_evo/src"),
             (HERE/"route.yml","/opt/delta2_evo/deployment/route.yml"),
             (HERE/"worker.mjs","/opt/delta2_evo/deployment/worker.mjs"),
             (HERE/"conditions.mjs","/opt/delta2_evo/deployment/conditions.mjs"),
             (ipc,"/run/evo")]
    return [s for src,dst in paths for s in bind(src,dst)] + bind(device,"/audit",False)


class NativeFork(Fork):
    """Same image, scratch archive and independent Git index as roll_seal.Fork."""
    user = None

    def _exec(self, args, **kwargs):
        if not self.user:
            return super()._exec(args, **kwargs)
        return docker(["exec","--user",self.user,"-w","/testbed",self.cid,*CLEAN,*args],**kwargs)

    def __enter__(self):
        image = self.seed["image"]
        require(re.fullmatch("sha256:[a-f0-9]{64}",image) and os.getuid() != 0,"invalid identity")
        # Docker seeds the anonymous volume from the frozen /testbed. The main
        # container owns the volume and --rm drops it after the last check.
        self.cid = docker(["run","-d",*FLAGS,"--name",self.name,"--label","rollout.dsh="+self.label,
                           "--mount","type=volume,dst=/testbed",*self.mounts,
                           "--entrypoint","/bin/sleep",image,"14400"], timeout=180).stdout.decode().strip()
        try:
            require(re.fullmatch("[a-f0-9]{64}",self.cid),"container id")
            info = json.loads(docker(["inspect","--format","{{json .Mounts}}",self.cid]).stdout)
            volumes = [m["Name"] for m in info if m["Type"]=="volume" and m["Destination"]=="/testbed"]
            require(len(volumes)==1 and re.fullmatch("[a-f0-9]{64}",volumes[0]),"missing branch volume")
            self.volume = "type=volume,src="+volumes[0]+",dst=/testbed"
            data = (self.pdir/"tmp.tar").read_bytes()
            require(sha(data)==self.seed["tmp"],"scratch archive changed")
            docker(["exec","-i",self.cid,"/bin/tar","-C","/tmp","-xpf","-"],input=data)
            self.verify(self.seed)
            # The source snapshot is root-owned. Prepare just the new anonymous
            # volume in a one-shot offline helper, with no API or host mounts.
            docker(["run","--rm","--pull","never","--network","none","--read-only",
                    "--security-opt=no-new-privileges","--cap-drop","ALL","--cap-add","CHOWN",
                    "--mount",self.volume,"--entrypoint","/bin/chown",image,
                    "-Rh",UID,"/testbed"],timeout=120)
            self.user = UID
            self.verify(self.seed)
            return self
        except BaseException:
            self.close()
            raise


def execute(world, job, goal, audit, offline):
    env = dict(EVO_DOMAIN="sweverified",DELTA2_TASK_ID=job["task"],DELTA2_VALIDATION_ID=job["experiment"],
               HLD_PLANNER_PROTOCOL="3",KZ_APPWORLD="0",HOME="/tmp",DSH_HOME="/audit/home",
               DSH_TELEMETRY_DISABLED="1",DELTA2_REVIEW="isolated",
               # Keep /tmp noexec and load the pinned binary directly from the read-only asset mount.
               NARB_DISABLE_NATIVE_CACHE="1",
               PATH="/opt/node/bin:/opt/miniconda3/envs/testbed/bin:/opt/miniconda3/bin:/usr/local/bin:/usr/bin:/bin",
               DSH_PERMISSION_MODE="danger-full-access",DSH_APPROVAL_POLICY="never",
               PYTHONDONTWRITEBYTECODE="1",OPENBLAS_NUM_THREADS="1",MKL_NUM_THREADS="1",OMP_NUM_THREADS="1",
               GIT_TERMINAL_PROMPT="0",GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL="/dev/null",
               LANG="C.UTF-8",LC_ALL="C.UTF-8",TZ="UTC")
    seconds = 120 if offline else job["wall"]
    cmd = ["docker","exec","-i","--user",UID,"-w","/testbed",world.cid,"/usr/bin/env","-i",
           *(k+"="+v for k,v in env.items()),"/usr/bin/timeout","-k","10",str(seconds),
           "/opt/node/bin/node","/opt/node_modules/@deepseek-ai/dsh/lib/bin.js","--profile","headless",
           "--patch","/opt/common.yml","--patch","/opt/delta2_evo/deployment/route.yml","--json","-"]
    with (audit/"dsh.jsonl").open("xb") as out, (audit/"dsh.stderr").open("xb") as err:
        return subprocess.run(cmd,input=goal.encode(),stdout=out,stderr=err,timeout=seconds+40).returncode


def lines(file):
    return [json.loads(z) for z in file.read_bytes().splitlines() if z] if file.exists() else []


def end_reason(meter,rc,elapsed,events,tools,offline):
    require(not meter['failed'] and meter['solver']>=1 and meter['offline']==offline,'unsettled meter')
    require(0<=tools<=600 and meter['physical']<=400,'technical limit overrun')
    if not offline:
        require(meter['solver']<=meter['physical'],'missing physical usage')
    if meter['limit']:
        why=meter['limit']
        require((why=='wall' and elapsed>=7199) or (why=='physical_requests' and meter['physical']==400)
                or (why=='tools' and tools==600) or (why=='output_limit' and meter['solver']<=200),'unproven limit')
        return why
    if not offline and rc in (124,137) and elapsed>=7199:
        return 'wall'
    require(events and events[-1]['type']=='final','no native final')
    blocked=any(e.get('phase')=='turn_end' and (e.get('reason') or {}).get('kind')=='blocked' for e in events[-3:])
    if blocked:
        if tools==600:return 'tools'
        if meter['physical']==400:return 'physical_requests'
        if elapsed>=7199:return 'wall'
        raise RuntimeError('unexplained native block')
    require(rc==0,'DSH exit '+str(rc))
    return None


def run(d,point,job,condition,gate):
    d = Path(d).resolve()
    require(point in DESIGN["points"] and job["arm"] in ("delta_v4","rb","high"),"not a frozen fork")
    task,arm = point["task"],job["arm"]
    item = ITEMS[task]
    pdir = OLD/"points"/point["id"]
    original = (pdir/"prefix.json").read_bytes()
    require(sha(original)==point["prefix_hash"] and sha((pdir/"base.diff").read_bytes())==point["patch"],
            "changed task prefix")
    offline = job["phase"]=="smoke"
    require(job["phase"] in ("smoke","formal","live") and job["cfg"]==CFG,"job drift")
    job = dict(job,task=task,benchmark="sweverified",workspace="/testbed",source=V4 if arm=="delta_v4" else None,
               wall=7200,prefix_seconds=0,prefix_requests=0,prefix_spent=0,prefix_tokens=0)
    content = dict(point={k:point[k] for k in ("task","id","tools","cut","prefix_hash","history_hash","patch")},
                   goal=item["goal"],original=original.decode())
    if arm=="rb":
        lock=DESIGN["memory"][task]
        require(sha(condition.encode())==lock["sha"] and lock["source"]!=task,"memory drift")
        content.update(memoryLock=dict(source=lock["source"],sha=lock["sha"]),memory=condition)
    else:
        require(not condition,"memory outside RB")
    audit = d/"audit"
    device = audit/"device"
    device.mkdir(parents=True,exist_ok=False)
    record = dict(plan=job["experiment"],point=point["id"],task=task,arm=arm,repeat=job["repeat"],
                  history=point["history_hash"],memory=sha((condition or "").encode()),image=point["image"],
                  tmp=point["tmp"],git=point["git"],base_patch=point["patch"],started=now(),offline=offline)
    require(not (d/"started.json").exists(),"duplicate attempt")
    save(d/"started.json",record)
    with gate(job,None,audit,offline) as ipc:
        save(ipc/"condition.json",content)
        world=NativeFork(item,point,pdir)
        world.mounts=mounts(device,ipc)
        with world:
            save(d/"ready.json",dict(**record,verified=now(),sandbox=world.name))
            spec=dict(workspace="/testbed",image=point["image"],dockerArgs=["--network","none","--mount",world.volume])
            with checks.reviewer(spec,ipc,audit) if arm=="delta_v4" else nullcontext():
                begin=time.monotonic()
                save(audit/'solver-start.json',dict(at=now(),monotonic=begin))
                rc=execute(world,job,item["goal"],audit,offline)
                elapsed=time.monotonic()-begin
            patch=world.patch().encode()
            (d/"workspace.diff").write_bytes(patch)
    meter=read(d/"meter.json")
    identity=read(device/"identity.json")
    require(identity['profile']['costPolicy'] is None and identity.get('config',{}).get('costPolicy') is None,
            'unexpected monetary guard')
    check=read(device/"initial-input.json")
    require(identity["dsh"]=="0.2.0-rc.2" and identity["arm"]==arm and identity["task"]==task and
            identity["point"]==point["id"] and identity["experiment"]==job["experiment"] and
            identity.get("source")==job["source"] and identity["prefix"]==point["prefix_hash"] and
            identity["memory"]==(record["memory"] if arm=="rb" else None) and
            identity["worker"]==sha((HERE/"worker.mjs").read_bytes()) and
            identity["conditions"]==sha((HERE/"conditions.mjs").read_bytes()) and
            identity["goal"]==sha(item["goal"].encode()) and identity["samples"]==1 and
            identity["solverTemperature"]==TEMPS[arm] and
            check["transcript"]==1 and check["goal"] and check["memory"]==int(arm=="rb"),"condition mismatch")
    events=lines(audit/"dsh.jsonl")
    tools=len(lines(device/"tools.jsonl"))
    limit=end_reason(meter,rc,elapsed,events,tools,offline)
    limited=bool(limit)
    if offline:
        require(not meter["physical"] and sha(patch)==point["patch"] and not limited and
                any(e["type"]=="tool_result" and e.get("status")!="error" and "/testbed" in str(e["result"])
                    for e in events),"no offline pwd or changed workspace")
    roles=Counter(e["role"] for e in lines(audit/"host-ledger.jsonl") if e.get("event")=="request")
    record.update(status="LimitsExceeded" if limited else "Submitted",turns=meter["solver"],
                  tools=tools,seconds=elapsed,cost_estimate=meter["spent"],roles=roles,
                  observations=identity["observations"],finished=now(),patch_sha=sha(patch),
                  changed=sha(patch)!=point["patch"],patch_bytes=len(patch),exit=rc,limit=limit)
    save(d/"solved.json",record)
    return record
