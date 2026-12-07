"""Finite CPU-only matched100 queue. No GPT automation or task time cutoff."""
from pathlib import Path
import collections
import fcntl
import hashlib
import json
import math
import os
import shutil
import sqlite3
import subprocess
import time
from r18_admission import apply as apply_r18

N=Path(__file__).resolve().parent
P=N.parent
OLD=P/'suz-two-bench-unbounded-20261027'
PY=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'


def read(path,default=None):
    try:return json.loads(path.read_text())
    except (OSError,ValueError):return {} if default is None else default


def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2));tmp.replace(path)


def identity(pid):
    try:
        stat=(Path('/proc')/str(pid)/'stat').read_text().rsplit(')',1)[1].split()
        return None if stat[0] in ['Z','X'] else int(stat[19])
    except OSError:return None


def root_for(job):
    entry=read(N/'control/run-root-overrides.json').get('/'.join(['suz',job['benchmark'],job['task']]))
    if not entry:return N
    root=Path(entry['root']);assert root in [P/'suz-v05-r18-20261028',P/'suz-v05-r20-20261028',P/'suz-v05-budget16-four-20261028',P/'suz-v05-r21-20261028',P/'suz-v05-r21-budget16-20261028']
    assert read(root/'validated.json').get('passed'),'Unvalidated engineering release'
    return root

def directory(job):return root_for(job)/'environments'/job['benchmark']/'runs/suz'/job['task']


def remaining(job):
    bucket=job['benchmark']+'/suz/'+job['task']
    with sqlite3.connect('file:'+str(N/'accounting/budget.sqlite')+'?mode=ro',uri=True,timeout=15) as db:
        total=db.execute('select coalesce(sum(charge),0) from calls').fetchone()[0]
        spent=db.execute('select coalesce(sum(charge),0) from calls where bucket=?',(bucket,)).fetchone()[0]
        cap=db.execute("select amount from limits where name='total'").fetchone()[0]
        assert cap==800
        task_cap=db.execute('select amount from limits where name=?',('bucket:'+bucket,)).fetchone()[0]
        assert task_cap==(16 if bucket in ['osworld/suz/035f41ba-6653-43ab-aa63-c86d449d62e5', 'osworld/suz/ce88f674-ab7a-43da-9201-468d38539e4a', 'webarena_verified/suz/648', 'webarena_verified/suz/697'] else 8)
    return task_cap-spent,800-total


def own_old_active():
    return sum(row.get('stage')=='running' and identity(row.get('pid'))==row.get('start_ticks')
               for row in read(OLD/'queue-state.json').get('rows',{}).values())


def mem_available():
    line=next(l for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))
    return int(line.split()[1])/1024**2


def outcome(job):
    root=directory(job);result=read(root/'result.json');score=result.get('official_score')
    error=result.get('error') or result.get('grading_error')
    status=str(result.get('agent_status',''))
    if any(x in status for x in ['transport failed','controller unavailable','controller exited','checkpoint unavailable']):error=status
    if isinstance(score,(int,float)) and math.isfinite(score) and not error:
        return dict(stage='scored',score=score,agent_status=result.get('agent_status'),result=str(root/'result.json'))
    return dict(stage='engineering_failure',score=score,error=error or read(root/'worker-status.json').get('error') or
                read(root/'deployment.json').get('error') or 'Worker exited without official result',result=str(root/'result.json'))


def main():
    lock=(N/'dispatch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    from release_gate import verify
    verify()
    jobs=read(N/'jobs.json',[]);assert len(jobs)==100
    state=read(N/'queue-state.json') or dict(started=time.time(),rows={str(i):dict(stage='pending') for i in range(100)})
    save(N/'queue-state.json',state)
    children={};turn=0
    while True:
        for key,row in list(state['rows'].items()):
            if row['stage']=='running' and (row.get('start_ticks') is None or identity(row['pid'])!=row['start_ticks']):
                if key in children:
                    proc,log=children.pop(key);proc.poll();log.close()
                state['rows'][key]={**row,**outcome(jobs[int(key)]), 'finished':time.time()}
        apply_r18(N,jobs,state,new_suz=True)
        active=[(key,row) for key,row in state['rows'].items() if row['stage']=='running']
        old_count=own_old_active();cfg=read(N/'control/concurrency.json')
        limit=cfg.get('max_active',32);assert 1<=limit<=33
        global_limit=cfg.get('global_with_prior_round',48);assert 1<=global_limit<=48
        hold=(OLD/'control/provider-hold.json').exists() or (N/'control/provider-hold.json').exists()
        space=shutil.disk_usage(N).free/1024**3;memory=mem_available()
        available=max(0,min(limit-len(active),global_limit-old_count-len(active)))
        for _ in range(available if not hold and not (N/'STOP').exists() and space>30 and memory>24 else 0):
            counts=collections.Counter(jobs[int(key)]['benchmark'] for key,row in state['rows'].items() if row['stage']=='running')
            candidate=None
            for offset in range(2):
                bench=['osworld','webarena_verified'][(turn+offset)%2]
                if counts[bench]>=cfg.get(bench,12 if bench=='osworld' else 20):continue
                if bench=='osworld' and memory<32:continue
                choices=[key for key,row in state['rows'].items() if row['stage']=='pending' and jobs[int(key)]['benchmark']==bench]
                if choices:candidate=choices[0];turn=(turn+offset+1)%2;break
            if candidate is None:break
            key=candidate;job=jobs[int(key)];room,total=remaining(job)
            if min(room,total)<.8458752:
                state['rows'][key]=dict(stage='budget_held',remaining_cny=room,reason='Cannot reserve next request within independent original cap');continue
            release=root_for(job)
            out=directory(job)
            if out.exists():raise RuntimeError('Never overwrite a prior paid attempt: '+str(out))
            env=dict(os.environ,PATH=str(PY.parent)+os.pathsep+os.environ.get('PATH',''),
                     CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
            if job['benchmark']=='webarena_verified':
                env['PYTHONPATH']=str(P/'private-network-ipam-r7-20261028')+os.pathsep+env.get('PYTHONPATH','')
                env['SUZ_PRIVATE_IPAM']='1'
            log=(N/'logs'/f'{key}.log').open('a')
            proc=subprocess.Popen([str(PY),'-u',str(release/'run_job.py'),'--job',key],cwd=release,env=env,stdout=log,stderr=log,start_new_session=True)
            state['rows'][key]=dict(**{k:v for k,v in state['rows'][key].items() if k not in ['stage','pid','start_ticks','started','execution_release','independent_remaining_cny']},stage='running',pid=proc.pid,start_ticks=identity(proc.pid),started=time.time(),
               execution_release=str(release),independent_remaining_cny=room)
            children[key]=(proc,log);save(N/'queue-state.json',state)
        groups={}
        for bench in ['osworld','webarena_verified']:
            rows=[state['rows'][str(i)] for i,j in enumerate(jobs) if j['benchmark']==bench]
            groups[bench]=dict(planned=50,scored=sum(r['stage']=='scored' for r in rows),
                passed=sum(r['stage']=='scored' and r.get('score',0)>=1 for r in rows),
                stages=dict(collections.Counter(r['stage'] for r in rows)))
        save(N/'queue-state.json',state)
        status=dict(time=time.time(),groups=groups,max_active=limit,own_active=sum(r['stage']=='running' for r in state['rows'].values()),
                    old_round_active=old_count,global_limit=global_limit,provider_hold=hold,memory_available_gib=round(memory,1),
                    free_disk_gib=round(space,1),cpu_only=True,gpt_scheduler=False,independent_total_budget_cny=800,per_task_cny=8,per_task_overrides_cny={'osworld/suz/035f41ba-6653-43ab-aa63-c86d449d62e5': 16, 'osworld/suz/ce88f674-ab7a-43da-9201-468d38539e4a': 16, 'webarena_verified/suz/648': 16, 'webarena_verified/suz/697': 16})
        save(N/'status.json',status)
        if all(r['stage'] not in ['pending','running'] for r in state['rows'].values()):break
        time.sleep(5)


if __name__=='__main__':main()
