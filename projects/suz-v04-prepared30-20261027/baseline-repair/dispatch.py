"""Finite authorized 720-run queue; no GPT automation or extra retries.

Drains after the already-running bare-baseline dispatcher. Each benchmark gets
a real zero-inference environment preflight before any paid task. Engineering
failures hold only their method/benchmark pair, preserving all other progress.
"""
import fcntl,json,os,shutil,subprocess,time
from pathlib import Path
R=Path(__file__).resolve().parent;C=R.parent;B=C.parent/'opencua-baseline-516-20261026'
LIMITS={'osworld':5,'webarena_verified':6,'androidworld':4}
def read(p,default=None):
    try:return json.loads(p.read_text())
    except (FileNotFoundError,json.JSONDecodeError):return default
def save(p,v):
    t=p.with_suffix('.tmp');t.write_text(json.dumps(v,indent=2));t.replace(p)
def baseline_running():
    for p in Path('/proc').glob('[0-9]*/cmdline'):
        try:
            text=p.read_bytes().replace(b'\0',b' ').decode()
            if str(B/'repair1/scale15.py') in text and text.lstrip().split(' ',1)[0].endswith('python'):return True
        except (OSError,UnicodeError):pass
    return False
def available():
    memory=next(int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))
    return memory>16*1024**3 and shutil.disk_usage(R).free>20*1024**3
def main():
    lock=(R/'queue.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    from release_gate import verify
    verify()
    jobs=read(R/'jobs.json');assert len(jobs)==720
    state=read(R/'queue-state.json',dict(done=[],held=[],started=[],preflight_failed=[]))
    active={};(R/'logs').mkdir(exist_ok=True);deadline=time.monotonic()+30*86400
    while time.monotonic()<deadline:
        for identity,(proc,handle,index,probe) in list(active.items()):
            if proc.poll() is None:continue
            handle.close();del active[identity]
            job=jobs[index];pair=job['benchmark']+'/'+job['arm']
            if probe:
                if proc.returncode:state['preflight_failed'].append(job['benchmark'])
            elif proc.returncode:state['held'].append(pair)
            else:state['done'].append(index)
            save(R/'queue-state.json',state)
        waiting=baseline_running()
        counts={b:sum(jobs[index]['benchmark']==b for _,_,index,_ in active.values()) for b in LIMITS}
        if not waiting and not (R/'STOP').exists() and available():
            for bench,limit in LIMITS.items():
                if bench in state['preflight_failed']:continue
                gate=read(R/'gates'/(bench+'.json'),{})
                if not gate.get('passed'):
                    if counts[bench]:continue
                    index=next(i for i,j in enumerate(jobs) if j['benchmark']==bench)
                    identity='preflight-'+bench;probe=True
                    candidates=[(identity,index,probe)]
                else:
                    candidates=[]
                    for index,job in enumerate(jobs):
                        if job['benchmark']!=bench or index in state['started'] or bench+'/'+job['arm'] in state['held']:continue
                        candidates.append((str(index),index,False))
                        if len(candidates)>=limit-counts[bench]:break
                for identity,index,probe in candidates:
                    if counts[bench]>=limit or len(active)>=15 or not available():break
                    interpreter=(B/'webarena_verified/.venv/bin/python') if bench=='webarena_verified' else (C/'.venv/bin/python')
                    env=dict(os.environ,CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',
                        PYTHONPATH=str(R)+':'+str(B/'osworld-repair1/.venv/lib/python3.12/site-packages'),
                        OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
                    cmd=[str(interpreter),'-u',str(R/'run_job.py'),'--job',str(index)]+(['--preflight'] if probe else [])
                    handle=(R/'logs'/(identity+'.log')).open('a')
                    proc=subprocess.Popen(cmd,cwd=R,env=env,stdout=handle,stderr=handle,start_new_session=True)
                    active[identity]=(proc,handle,index,probe);counts[bench]+=1
                    if not probe:state['started'].append(index);save(R/'queue-state.json',state)
        pending=sum(i not in state['started'] for i in range(len(jobs)))
        save(R/'queue-status.json',dict(time=time.time(),pid=os.getpid(),stage='waiting_for_bare_baseline' if waiting else 'dispatching',
            planned=720,started=len(state['started']),finished=len(state['done']),pending=pending,
            active=[dict(job=i,preflight=p,benchmark=jobs[i]['benchmark'],method=jobs[i]['arm']) for _,_,i,p in active.values()],
            held_pairs=sorted(set(state['held'])),preflight_failed=state['preflight_failed'],limits=LIMITS,
            cpu_only=True,gpt_automation=False,budget_cny=5760,per_task_cny=8))
        if (R/'STOP').exists() and not active:break
        if not waiting and not active and (pending==0 or all(
            j['benchmark'] in state['preflight_failed'] or j['benchmark']+'/'+j['arm'] in state['held'] or i in state['started']
            for i,j in enumerate(jobs))):break
        time.sleep(15)
    save(R/'queue-exited.json',dict(time=time.time(),state=state))
if __name__=='__main__':main()
