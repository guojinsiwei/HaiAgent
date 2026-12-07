"""Freeze old admission, preserve passing tasks, interrupt only faulted attempts."""
from pathlib import Path
import collections,json,os,signal,time
import psutil
P=Path('/data/share/lizh639');OLD=P/'kam-stability-rollout-20261029';N=P/'kam-yz-engineering-rerun-20261029'
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,indent=2))
def identity(pid):
    try:
        v=Path('/proc',str(pid),'stat').read_text().rsplit(')',1)[1].split()
        return int(v[19]) if v[0] not in ('Z','X') else None
    except (OSError,ValueError):return None
def owned(row):
    pid=row.get('pid')
    if not pid or identity(pid)!=row.get('start_ticks'):return False
    cmd=Path('/proc',str(pid),'cmdline').read_bytes().replace(b'\0',b' ').decode(errors='replace')
    assert str(OLD)+'/' in cmd and os.getpgid(pid)==pid,('ownership mismatch',pid)
    return True
assert not (N/'rollout-plan.json').exists(),'Selection already frozen; inspect receipt'
(OLD/'STOP').write_text('User authorized engineering repair reruns; admission handed to isolated repair queue.\n')
dispatcher=read(OLD/'dispatch-process.json')
if owned(dispatcher):os.kill(dispatcher['pid'],signal.SIGTERM)
time.sleep(1)
assert not owned(dispatcher),'Old dispatcher did not stop'
jobs=read(N/'jobs.json');old=read(OLD/'queue-state.json');selected=[];foreign=[];preserved=[];stopped=[]
save(N/'history/old-queue-before.json',old)
for key,row in old['rows'].items():
    j=jobs[int(key)];out=OLD/'environments'/j['benchmark']/'runs/suz'/j['task'];result=read(out/'result.json')
    score=result.get('official_score')
    if isinstance(score,(int,float)) and score>=1:
        preserved.append({'job':int(key),'reason':'passed','result':str(out/'result.json')});continue
    faults=[]
    if row['stage'] in ('engineering_failure','budget_held'):faults.append(row['stage'])
    if result.get('error') or result.get('grading_error'):faults.append('worker_or_grading_error')
    p=out/'agent.jsonl'
    if p.exists():
        for line in p.read_text(errors='replace').splitlines():
            try:e=json.loads(line)
            except ValueError:continue
            if e.get('event') in ['role_protocol_rejected','solver_protocol_rejected','hld_critic_protocol_exit']:
                faults.append(e['event']+': '+str(e.get('reason',e.get('stage',''))))
    p=out/'transport-events.jsonl'
    if p.exists():
        for line in p.read_text(errors='replace').splitlines():
            try:e=json.loads(line)
            except ValueError:continue
            if e.get('phase') in ['network_error','response_error','recovery_stopped']:faults.append('transport:'+e['phase'])
    record={'job':int(key),'benchmark':j['benchmark'],'task':j['task'],'prior_directory':str(out),'faults':list(dict.fromkeys(faults))}
    if owned(row):
        leader=psutil.Process(row['pid']);processes=[leader]+leader.children(recursive=True)
        tracked=[{'pid':p.pid,'start_ticks':identity(p.pid)} for p in processes]
        foreign.append({**record,**{k:row[k] for k in ['pid','start_ticks']},'processes':tracked,
                        'disposition':'stopping_for_retry' if faults else 'finish_existing'})
        if faults:
            # SIGINT lets environment finally blocks stop their own containers.
            os.killpg(row['pid'],signal.SIGINT);stopped.append(record)
            row.update(stage='interrupted_for_engineering_repair',interrupted_at=time.time())
    if faults or row['stage']=='pending':selected.append({**record,'reason':'engineering_retry' if faults else 'pending'})
    elif row['stage']!='running':preserved.append({**record,'reason':'completed_without_engineering_fault'})
selected.sort(key=lambda r:(r['reason']!='engineering_retry',r['job']))
save(N/'rollout-plan.json',{'created':time.time(),'selected':selected,'preserved':preserved,'parent':str(OLD),
    'original_cohort':str(P/'kam-matched100-20261029/jobs.json'),'total_limit_cny':800,'bucket_limit_cny':8,
    'fresh_environments':True,'copy_prior_agent_context':False,'historical_charges_retained':True})
save(N/'foreign-workers.json',foreign);save(OLD/'queue-state.json',old)
save(N/'history/stop-faulted.json',{'dispatcher':dispatcher,'interrupted':stopped,'foreign':foreign,'time':time.time()})
print(json.dumps({'selected':len(selected),'reasons':dict(collections.Counter(r['reason'] for r in selected)),
    'interrupted_faulted':len(stopped),'healthy_inherited':sum(r['disposition']=='finish_existing' for r in foreign),
    'passed_preserved':sum(r.get('reason')=='passed' for r in preserved)}))
