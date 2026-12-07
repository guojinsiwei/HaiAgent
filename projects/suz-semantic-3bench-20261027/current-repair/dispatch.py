"""Finite 150-task priority campaign, shared capacity, no inference in scheduler."""
import collections,fcntl,hashlib,json,math,os,shutil,subprocess,sys,time
from pathlib import Path
from priority import acquire,release,processes
from run_job import output
from release_gate import verify
R=Path(__file__).resolve().parent;B=R.parent/'opencua-baseline-516-20261026'
LIMITS={'osworld':14,'webarena_verified':8,'androidworld':10}
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
def save(p,v):
    t=p.with_suffix('.tmp');t.write_text(json.dumps(v,indent=2));t.replace(p)
def gate_passed(benchmark,verified):
    gate=read(R/'gates'/(benchmark+'.json'))
    return (gate.get('passed') is True and gate.get('benchmark')==benchmark
            and gate.get('release_sha256')==verified['release_sha256'] and gate.get('model_calls')==0)
def refresh_gates(state,verified):
    # A manually repaired zero-inference preflight can unblock a restarted queue.
    state['preflight_failed']=[b for b in state['preflight_failed'] if not gate_passed(b,verified)]
def completed_ok(job,probe,verified):
    if probe:return gate_passed(job['benchmark'],verified)
    out=output(job);result=read(out/'result.json');score=result.get('official_score')
    if (not isinstance(score,(int,float)) or not math.isfinite(score)
            or result.get('error') or result.get('grading_error') or not read(out/'controller.json')):return False
    try:
        return any(e.get('event')=='role_output' and e.get('role')=='converter'
                   for e in (json.loads(line) for line in (out/'agent.jsonl').read_text().splitlines() if line.strip()))
    except (OSError,ValueError,AttributeError):return False
def process_identity(pid):
    """Read only process metadata; a zombie is already finished even before reaping."""
    root=Path('/proc')/str(pid)
    try:
        fields=(root/'stat').read_text().rsplit(')',1)[1].split()
        if fields[0] in {'Z','X'}:return None
        command=[p.decode() for p in (root/'cmdline').read_bytes().split(b'\0') if p]
        return dict(start_ticks=int(fields[19]),command=command)
    except (FileNotFoundError,ProcessLookupError):return None
def matching_command(command,script,index,probe):
    # Require the exact script argument and task flags, not a substring in a shell command.
    if command.count(script)!=1 or command.count('--job')!=1:return False
    position=command.index(script)
    if position not in (1,2) or (position==2 and command[1]!='-u'):return False
    expected=['--job',str(index)]+(['--preflight'] if probe else [])
    if command[position+1:]!=expected:return False
    try:actual=int(command[command.index('--job')+1])
    except (ValueError,IndexError):return False
    return actual==index and ('--preflight' in command)==probe
class AdoptedProcess:
    """Poll an orphaned worker without waitpid, signalling, or restarting it."""
    def __init__(self,row,index,probe,job,verified):
        self.pid=int(row['pid']);self.returncode=None;self.job=job;self.probe=probe;self.verified=verified
        self.script=str(R/'run_job.py');self.index=index
        if self.pid<=1 or str(row.get('script',row.get('expected_script',self.script)))!=self.script:
            raise RuntimeError('Invalid adoption process identity')
        identity=process_identity(self.pid);self.start_ticks=identity['start_ticks'] if identity else None
        if identity and (not matching_command(identity['command'],self.script,index,probe)
                or (row.get('start_ticks') is not None and int(row['start_ticks'])!=self.start_ticks)):
            raise RuntimeError('Adoption PID does not match expected worker: '+str(self.pid))
    def poll(self):
        if self.returncode is not None:return self.returncode
        identity=process_identity(self.pid)
        if identity and identity['start_ticks']==self.start_ticks:
            if not matching_command(identity['command'],self.script,self.index,self.probe):
                raise RuntimeError('Adopted worker changed command: '+str(self.pid))
            return None
        self.returncode=0 if completed_ok(self.job,self.probe,self.verified) else 1
        return self.returncode
def recover_active(state,jobs,verified):
    adoption=read(R/'adoption.json') if (R/'adoption.json').exists() else read(R/'status.json')
    rows=adoption if isinstance(adoption,list) else adoption.get('active',[])
    active={};represented=set();pids=set()
    for row in rows:
        index=int(row.get('index',row.get('job')));probe=row.get('preflight',False)
        if not isinstance(probe,bool) or not 0<=index<len(jobs):raise RuntimeError('Invalid adoption task')
        key=('preflight-' if probe else '')+str(index)
        if key in active or int(row['pid']) in pids:raise RuntimeError('Duplicate adopted worker')
        pids.add(int(row['pid']))
        if not probe:
            if index not in state['started']:raise RuntimeError('Adopted task was never recorded as started')
            represented.add(index)
        proc=AdoptedProcess(row,index,probe,jobs[index],verified)
        if not probe and index in state['done']:
            if proc.poll() is None:raise RuntimeError('Completed task still has a live adopted worker')
            continue
        active[key]=(proc,None,index,probe)
    missing=set(state['started'])-set(state['done'])-represented
    if missing:raise RuntimeError('Unfinished jobs need explicit adoption metadata: '+str(sorted(missing)))
    return active
def ready(job):
    if job['benchmark']!='webarena_verified':return True
    root=R/'environments/webarena_verified';task=read(root/job['path'])
    return bool(task.get('sites')) and all(read(root/'sites'/(s+'.json')).get('stage')=='ready' for s in task['sites'])
def task_paused(index):
    return str(index) in read(R/'task-holds.json').get('jobs',{})
def old_counts():
    counts=collections.Counter()
    sources=[(B/'repair2/dispatch.py',B/'repair2/status.json','active'),
             (B/'repair1/scale15.py',B/'repair1/scale15-status.json','dispatcher_jobs'),
             (R.parent/'gui-methods-3x80-20261026/opencua-r1/dispatch.py',R.parent/'gui-methods-3x80-20261026/opencua-r1/queue-status.json','active')]
    for script,path,key in sources:
        if processes(script):
            for row in read(path).get(key,[]):counts[row['benchmark']]+=1
    return counts
def available():
    mem=next(int(l.split()[1]) for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))/1024**2
    return mem,shutil.disk_usage(R).free/1024**3
def main():
    lock=(R/'dispatch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    verified=verify();jobs=read(R/'jobs.json');assert len(jobs)==150
    state=read(R/'queue-state.json') or {}
    for name in ('started','done','failed','held','preflight_failed','canary_passed','preflight_started'):state.setdefault(name,[])
    refresh_gates(state,verified);active=recover_active(state,jobs,verified)
    save(R/'queue-state.json',state)
    if (R/'adoption.json').exists():(R/'adoption.json').rename(R/('adoption-used-'+str(time.time_ns())+'.json'))
    deadline=time.monotonic()+30*86400;acquire()
    while time.monotonic()<deadline:
        # An audited infrastructure-only revision can publish a new release lock
        # and fresh benchmark gates while already-started workers keep running.
        current_release=hashlib.sha256((R/'release-lock.json').read_bytes()).hexdigest()
        if current_release!=verified['release_sha256']:verified=verify()
        for key,(proc,handle,index,probe) in list(active.items()):
            if proc.poll() is None:continue
            if handle is not None:handle.close()
            del active[key];job=jobs[index];b=job['benchmark']
            if probe:
                if proc.returncode:state['preflight_failed'].append(b)
            else:
                state['done'].append(index)
                if proc.returncode:
                    state['failed'].append(index)
                    if b not in state['canary_passed']:state['held'].append(b)
                elif b not in state['canary_passed']:state['canary_passed'].append(b)
            save(R/'queue-state.json',state)
        refresh_gates(state,verified)
        old=old_counts();own=collections.Counter(jobs[i]['benchmark'] for _,_,i,_ in active.values())
        mem,disk=available();candidates=[];blocked=[]
        for b in LIMITS:
            if b in state['preflight_failed'] or b in state['held']:continue
            pending=[i for i,j in enumerate(jobs) if j['benchmark']==b and i not in state['started'] and not task_paused(i)]
            eligible=[i for i in pending if ready(jobs[i])]
            blocked.extend(i for i in pending if i not in eligible)
            if not gate_passed(b,verified):
                if not own[b] and eligible and b not in state['preflight_started']:
                    # Prefer simple available single-site Web tasks for the plumbing check.
                    if b=='webarena_verified':eligible.sort(key=lambda i:(len(read(R/'environments'/b/jobs[i]['path'])['sites']),jobs[i]['task']))
                    candidates.append((eligible[0],True))
            elif own[b]==0 or b in state['canary_passed']:
                for i in eligible[:LIMITS[b] if b in state['canary_passed'] else 1]:candidates.append((i,False))
        if candidates or active:acquire()
        elif blocked:release()
        for index,probe in candidates:
            b=jobs[index]['benchmark']
            if (R/'STOP').exists() or old[b]+own[b]>=LIMITS[b] or sum(old.values())+len(active)>=32 or mem<18 or disk<20:continue
            key=('preflight-' if probe else '')+str(index)
            log=(R/'logs'/(key+'.log')).open('a')
            cmd=[sys.executable,'-u',str(R/'run_job.py'),'--job',str(index)]+(['--preflight'] if probe else [])
            if probe:state['preflight_started'].append(b)
            else:state['started'].append(index)
            save(R/'queue-state.json',state)
            proc=subprocess.Popen(cmd,cwd=R,env=dict(os.environ,CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1'),stdout=log,stderr=log,start_new_session=True)
            active[key]=(proc,log,index,probe);own[b]+=1;mem-=8
        stage='dispatching' if active else ('waiting_for_sites' if blocked else 'waiting_for_capacity')
        status=dict(time=time.time(),pid=os.getpid(),stage=stage,planned=150,started=len(state['started']),finished=len(state['done']),failed=len(state['failed']),
            active=[dict(job=i,benchmark=jobs[i]['benchmark'],task=jobs[i]['task'],pid=p.pid,preflight=probe,
                         script=str(R/'run_job.py'),start_ticks=(process_identity(p.pid) or {}).get('start_ticks')) for p,_,i,probe in active.values()],
            other_active=dict(old),limits=LIMITS,held=state['held'],preflight_failed=state['preflight_failed'],canary_passed=state['canary_passed'],
            paused_tasks=read(R/'task-holds.json').get('jobs',{}),
            waiting_sites=[dict(benchmark=jobs[i]['benchmark'],task=jobs[i]['task']) for i in blocked],memory_available_gib=round(mem,1),cpu_only=True,total_budget_cny=1200,task_budget_cny=8,release_sha256=verified['release_sha256'])
        save(R/'status.json',status)
        if not active and ((R/'STOP').exists() or len(state['done'])==150 or (not candidates and not blocked)):
            release();save(R/'queue-exited.json',dict(time=time.time(),state=state));break
        time.sleep(10)
    else:release();save(R/'queue-exited.json',dict(time=time.time(),reason='30-day finite queue deadline',state=state))
    lock.close()
if __name__=='__main__':main()
