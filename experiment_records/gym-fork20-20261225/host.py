"""Isolated SWE-Gym continuations from sealed public tool prefixes."""
import uuid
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

import fork_gate
from fork_gate import require,gate
from infra_tb import ROOT, now, read, save, serial, sha

HERE = Path(__file__).resolve().parent
EAD = ROOT.parent / "ead-v4-dsh-deepseek-25-20261220"
V = ROOT.parent / "dv4-original-25-20261219/runtime-d5ce0fbb36ecb30ca80a"
V4 = "d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea"
UID = f"{os.getuid()}:{os.getgid()}"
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
    return p


pins()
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



import mixed_gym
METHODS={'swegym':mixed_gym}

def cache_mask(args):
    masks=[args[i+1] for i,x in enumerate(args) if x=='--tmpfs' and args[i+1].startswith('/opt/miniconda3/pkgs:')]
    require(len(masks)==1 and {'ro','nosuid','nodev','noexec'}.issubset(masks[0].split(':',1)[1].split(',')),'cache not masked')
    return masks[0]

# The historical reviewer forwards --mount only. Add the package-cache mask
# explicitly to its independent, offline, read-only review command.
_review_command=checks.command
def masked_review(spec,name,cwd,check):
    args=_review_command(spec,name,cwd,check)
    require('--read-only' in args and args[args.index('--network')+1]=='none' and
            spec['workspace']=='/testbed' and '--entrypoint' in args,'unsafe reviewer')
    i=args.index('--entrypoint')
    return args[:i]+['--tmpfs',cache_mask(spec['dockerArgs'])]+args[i:]
checks.command=masked_review

def execute(spec,job,goal,audit,offline,ipc):
    name='gym20-'+uuid.uuid4().hex[:16]
    env={**spec['environment'],'EVO_DOMAIN':job['benchmark'],'DELTA2_TASK_ID':job['task'],'DSH_HOME':'/audit/home','DSH_TELEMETRY_DISABLED':'1',
         'DELTA2_REVIEW':'isolated','DELTA2_VALIDATION_ID':job['experiment'],'HLD_PLANNER_PROTOCOL':'3',
         'NARB_DISABLE_NATIVE_CACHE':'1','KZ_APPWORLD':'0','PATH':'/opt/node/bin:/opt/miniconda3/envs/testbed/bin:/opt/miniconda3/bin:/usr/local/bin:/usr/bin:/bin',
         'DSH_PERMISSION_MODE':'danger-full-access','DSH_APPROVAL_POLICY':'never','PYTHONDONTWRITEBYTECODE':'1'}
    args=['docker','run','--init','--pull','never','--rm','-i','--name',name,*spec['dockerArgs']]
    for k,v in env.items():args+=['-e',k+'='+v]
    args+=mounts(audit/'device',ipc)
    args+=[spec['image'],'/opt/node/bin/node','/opt/node_modules/@deepseek-ai/dsh/lib/bin.js','--profile','headless',
           '--patch','/opt/common.yml','--patch','/opt/delta2_evo/deployment/route.yml','--json','-']
    with (audit/'dsh.jsonl').open('xb') as out,(audit/'dsh.stderr').open('xb') as err:
        with subprocess.Popen(args,stdin=subprocess.PIPE,stdout=out,stderr=err) as proc:
            try:
                proc.communicate(input=goal.encode(),timeout=120 if offline else job['wall'])
            except subprocess.TimeoutExpired:
                subprocess.run(['docker','stop','-t','4',name],capture_output=True,timeout=30)
                proc.wait(timeout=15)
                return 124
            return proc.returncode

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



def run(d,point,job,memory):
    d=Path(d).resolve()
    task,arm=point['task'],job['arm']
    goal=point['instruction']
    offline=job['phase']=='smoke'
    require(d.is_relative_to(HERE) and job['benchmark']=='swegym' and job['workspace']=='/testbed'
            and job['source']==(V4 if arm=='delta_v4' else None) and job['wall']==7200,'job profile')
    require(job['cfg']==CFG and job['point']==point['id'] and job['task']==task,'job drift')
    require(point["benchmark"]==job["benchmark"],"benchmark drift")
    require(point['records'] and goal.strip(),'empty prefix or instruction')
    original=serial(point['records'])
    public=dict(task=task,id=point['id'],goal_sha=sha(goal.encode()),prefix_hash=sha(original),tools=len(point['records']))
    payload=dict(point=public,goal=goal,original=original.decode())
    msha=None
    if arm=='rb':
        if isinstance(memory,str):
            info=fork_gate._plan['memory'][task]
            memory=dict(task=task,memory=memory,source=info['source'],sha=info['sha'])
        msha=memory['sha']
        require(sha(memory['memory'].encode())==msha and memory['source']!=task and memory['task']==task,'RB memory')
        payload.update(memoryLock=dict(source=memory['source'],sha=msha),memory=memory['memory'])
    else:
        require(memory is None,'unexpected memory')
    audit=d/'audit'
    device=audit/'device'
    device.mkdir(parents=True,exist_ok=False)
    record=dict(plan=job['experiment'],point=point['id'],task=task,arm=arm,repeat=job['repeat'],
                history=sha(original),memory=msha,image=point['image'],initial_sha=point['initial_sha'],
                started=now(),offline=offline)
    save(d/'started.json',record)
    def solve(spec):
        args=spec['dockerArgs']
        network=args[args.index('--network')+1]
        require(spec['workspace']=='/testbed' and spec['image']==point['image'] and
                args.count('--network')==1 and network=='none','solve environment')
        mask=cache_mask(args)
        save(d/'ready.json',dict(**record,verified=now(),network=network,cache_mask=mask))
        if offline and arm=='delta_v4':
            probe=checks.execute(spec,'/testbed','test "$PWD" = /testbed && test -z "$(ls -A /opt/miniconda3/pkgs)" && pwd')
            require(probe['code']==0 and probe['out'].strip()=='/testbed','reviewer smoke check failed')
            save(audit/'reviewer-smoke.json',dict(offline=True,cache_empty=True,workspace='/testbed'))
        with gate(job,None,audit,offline) as ipc:
            save(ipc/'condition.json',payload)
            with checks.reviewer(spec,ipc,audit) if arm=='delta_v4' else nullcontext():
                begin=time.monotonic()
                save(audit/'solver-start.json',dict(at=now(),monotonic=begin))
                rc=execute(spec,job,goal,audit,offline,ipc)
                elapsed=time.monotonic()-begin
                save(audit/'exit.json',dict(rc=rc,elapsed=elapsed))

        return verify_solve()
    def verify_solve():
        meter=read(d/'meter.json')
        end=read(audit/'exit.json')
        rc,elapsed=end['rc'],end['elapsed']
        identity=read(device/'identity.json')
        check=read(device/'initial-input.json')
        require(identity['profile']['costPolicy'] is None and identity['dsh']=='0.2.0-rc.2' and
                identity['arm']==arm and identity['task']==task and identity['point']==point['id'] and
                identity['experiment']==job['experiment'] and identity.get('source')==job['source'] and
                identity['prefix']==sha(original) and identity['memory']==msha and
                identity['worker']==sha((HERE/'worker.mjs').read_bytes()) and
                identity['conditions']==sha((HERE/'conditions.mjs').read_bytes()) and
                identity['goal']==sha(goal.encode()) and identity['samples']==1 and identity['solverTemperature']==TEMPS[arm]
                and check['transcript']==1 and check['goal'] and check['memory']==int(arm=='rb'),'condition mismatch')
        events=lines(audit/'dsh.jsonl')
        tools=len(lines(device/'tools.jsonl'))
        limit=end_reason(meter,rc,elapsed,events,tools,offline)
        if offline:
            require(not meter['physical'] and not limit and
                    any(e['type']=='tool_result' and e.get('status')!='error' and '/testbed' in str(e['result'])
                        for e in events),'no offline pwd or changed workspace')
        roles=Counter(e['role'] for e in lines(audit/'host-ledger.jsonl') if e.get('event')=='request')
        record.update(status='LimitsExceeded' if limit else 'Submitted',turns=meter['solver'],
                      tools=tools,seconds=elapsed,cost_estimate=meter['spent'],tokens=meter['tokens'],roles=roles,
                      observations=identity['observations'],finished=now(),exit=rc,limit=limit)
        save(d/'solved.json',record)

        return True

    if offline:
        # The starting state already went through the independent native verifier.
        # Exercise the actual worker, reviewer and gate without resubmitting it.
        base=HERE/'priors'/task
        prior=read(base/'audit/official.json')
        require(prior['prior'] and prior['point']==point['id'] and prior['score']==0 and
                prior['public_state']==point['initial_sha'] and prior['patch_sha256']==sha(b''),
                'unverified starting state')
        h=mixed_gym.adapter()
        work=base/'scratch/work'
        require((work/'EVO_TASK.md').read_bytes()==goal.encode(),'goal drift')
        args=['--network','none',*h.bind(work,'/testbed'),*h.bind(base/'scratch/ref/index','/opt/evo-base'),
              '--tmpfs',mixed_gym.MASK]
        h.invoke(solve,job,point['image'],args,'/testbed')
        return dict(record,prior=prior['grade_id'])
    score=METHODS[job['benchmark']].run(point,job,d,solve,offline)
    require(score in (0,1) and read(audit/'official.json')['score']==score and
            (d/'solved.json').exists() and (not offline or score==0),'score drift')
    return dict(record,score=int(score))
