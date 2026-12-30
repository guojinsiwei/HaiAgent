"""Isolated TB2.1 continuations from sealed, pre-write tool prefixes."""
import importlib.util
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



from delta2_evo.datasets.host import invoke
from functools import lru_cache

@lru_cache
def adapter(i):
    name,checksum=[
        ('dr-five25-20261219','7619078ecd50daff4ca11d333af80d9b1335bc329c609be24d40aa400cf07c91'),
        ('dv5-pair25-20261219','af34565bffa593998b6feebc7f9ab6dba9df32e698a2b9ce83f4a10d8f16dd69')
    ][i]
    p=ROOT.parent/name/'tbnew/adapter.py'
    require(sha(p.read_bytes())==checksum,'TB adapter drift')
    spec=importlib.util.spec_from_file_location('tb_suite_'+str(i),p)
    m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

def resolve(point):
    t=point['task']
    m=adapter(int(t not in ('gcode-to-text','path-tracing')))
    row=m._row('tb21',t)
    require(row in read(m.HERE/'rows.json') and row['image_id']==point['image'] and
            row['source_sha']==point['source_sha'] and row['revision']==point['source']['revision'],'environment drift '+t)
    return m,row

def execute(spec,job,goal,audit,offline,ipc):
    name='tb-fork-'+uuid.uuid4().hex[:16]
    env={**spec['environment'],'EVO_DOMAIN':'tb21','DSH_HOME':'/audit/home','DSH_TELEMETRY_DISABLED':'1',
         'DELTA2_REVIEW':'isolated','PATH':'/opt/node/bin:/opt/miniconda3/envs/testbed/bin:/opt/miniconda3/bin:/usr/local/bin:/usr/bin:/bin',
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
    require(job['cfg']==CFG and job['point']==point['id'] and job['task']==task,'job drift')
    m,row=resolve(point)
    original=serial(point['records'])
    public=dict(task=task,id=point['id'],goal_sha=sha(goal.encode()),prefix_hash=sha(original),tools=len(point['records']))
    payload=dict(point=public,goal=goal,original=original.decode())
    msha=None
    if arm=='rb':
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
    scratch=d/'scratch'
    work=scratch/'work'
    work.mkdir(parents=True)
    taskdir=m._tb._prepare(row,work)
    require(m._tb.tree(work)==point['initial_sha'] and (work/'EVO_TASK.md').read_text()==goal,'prefix workspace drift '+task)
    save(d/'ready.json',dict(**record,verified=now()))
    def solve(spec):
        require(spec['workspace']=='/app' and spec['image']==point['image'] and
                spec['dockerArgs'][spec['dockerArgs'].index('--network')+1]=='none','wrong solve environment')
        with gate(job,None,audit,offline) as ipc:
            save(ipc/'condition.json',payload)
            with checks.reviewer(spec,ipc,audit) if arm=='delta_v4' else nullcontext():
                begin=time.monotonic()
                save(audit/'solver-start.json',dict(at=now(),monotonic=begin))
                rc=execute(spec,job,goal,audit,offline,ipc)
                elapsed=time.monotonic()-begin
                save(audit/'exit.json',dict(rc=rc,elapsed=elapsed))
        return True
    invoke(solve,job,row['image_id'],['--network','none',*bind(work,'/app',False)],'/app')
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
    require(not any(f.is_symlink() or not (f.is_file() or f.is_dir()) for f in work.rglob('*')),'workspace links')
    if offline:
        require(not meter['physical'] and m._tb.tree(work)==point['initial_sha'] and not limit and
                any(e['type']=='tool_result' and e.get('status')!='error' and '/app' in str(e['result'])
                    for e in events),'no offline pwd or changed workspace')
    roles=Counter(e['role'] for e in lines(audit/'host-ledger.jsonl') if e.get('event')=='request')
    record.update(status='LimitsExceeded' if limit else 'Submitted',turns=meter['solver'],
                  tools=tools,seconds=elapsed,cost_estimate=meter['spent'],tokens=meter['tokens'],roles=roles,
                  observations=identity['observations'],finished=now(),exit=rc,limit=limit)
    save(d/'solved.json',record)
    if not offline:
        record.update(score=grade(d,point))
    return record

def grade(d,point):
    import shutil
    m,row=resolve(point)
    work=d/'scratch/work'
    require(read(d/'solved.json')['point']==point['id'] and not (d/'audit/official.json').exists(),'grading identity')
    require(not any(f.is_symlink() or not (f.is_file() or f.is_dir()) for f in work.rglob('*')),'workspace links')
    checkout=d/'scratch/grade'
    logs=d/'audit/verifier'
    logs.mkdir()
    shutil.copytree(work,checkout)
    require(not (checkout/'test_output').exists(),'pre-existing output')
    result=m._tb._grade(row,m._tb.TB/point['task'],checkout,logs)
    save(d/'audit/official.json',dict(result,id=row['id'],revision=row['revision'],initial_sha=point['initial_sha'],
        image_id=row['image_id'],source_sha=row['source_sha']))
    return result['score']
