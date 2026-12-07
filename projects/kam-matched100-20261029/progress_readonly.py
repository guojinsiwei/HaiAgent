"""Read-only live snapshot. No model calls, queue changes, or remote writes."""
from pathlib import Path
import collections,datetime,json,math,re,shutil,sqlite3,time
N=Path('/data/share/lizh639/kam-matched100-20261029')
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
def live(row):
    try:
        s=Path('/proc',str(row['pid']),'stat').read_text().rsplit(')',1)[1].split()
        return s[0] not in ('Z','X') and int(s[19])==row['start_ticks']
    except (OSError,KeyError,ValueError):return False
def clean(s):
    return re.sub(r'(?i)(sk-[\w-]{12,}|bearer\s+\S+)','[REDACTED]',str(s))[:400]
out={'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'groups':{},'faults':[]}
status=read(N/'status.json');queue=read(N/'queue-state.json');rows=queue.get('rows',{})
out['status_age_seconds']=round(time.time()-status.get('time',0),1)
out['status_groups']=status.get('groups',{})
out['queue_stage_counts']=dict(collections.Counter(r.get('stage') for r in rows.values()))
active=[(k,r) for k,r in rows.items() if r.get('stage')=='running']
out['actual_live_jobs']=sum(live(r) for k,r in active)
out['running_row_sample']=[dict(key=k,**{x:r.get(x) for x in ('benchmark','task','stage','started','start_time','pid')},alive=live(r)) for k,r in active[:3]]
out['dispatch_alive']=live(read(N/'dispatch-process.json'))
out['concurrency']=read(N/'control/concurrency.json')
out['run_root_overrides']=read(N/'control/run-root-overrides.json')
for b in ('osworld','webarena_verified'):
    cfg=read(N/'environments'/b/'model-config.json');counts=collections.Counter();scores=[];faults=0;stages=collections.Counter();details=[]
    holds={}
    for k in ('provider_hold_file','shared_api_pause_file'):
        if cfg.get(k):
            h=read(Path(cfg[k]));holds[k]={x:clean(h[x]) if x in ('reason','error') else h[x] for x in ('active','paused','hold','reason','error','time','until') if x in h}
    for d in sorted((N/'environments'/b/'runs/suz').glob('*')):
        if not d.is_dir():continue
        r=read(d/'result.json');w=read(d/'worker-status.json');dep=read(d/'deployment.json')
        stages[w.get('stage',dep.get('stage','setup'))]+=1
        score=r.get('official_score');agent=r.get('agent_status')
        if r:counts[str(agent)]+=1
        scored=isinstance(score,(int,float)) and math.isfinite(score)
        if scored:scores.append(score)
        error=r.get('error') or r.get('grading_error') or w.get('error') or dep.get('error')
        fault=bool(error) or any(t in str(agent).lower() for t in ('token bound','controller unavailable','protocol','transport','disconnected','http error','timeout','curl','connection'))
        if fault:
            faults+=1;out['faults'].append({'benchmark':b,'task':d.name,'status':clean(agent),'error':clean(error),'score':score,'steps':r.get('executed_batches')})
        if scored:details.append({'task':d.name,'score':score,'status':clean(agent),'fault':fault,'steps':r.get('executed_batches')})
    out['groups'][b]={'created':sum(stages.values()),'stages':dict(stages),'scored':len(scores),'passed':sum(s>=1 for s in scores),
        'normal_scored':sum(not d['fault'] for d in details),'normal_passed':sum(not d['fault'] and d['score']>=1 for d in details),
        'fault_count':faults,'agent_status_counts':dict(counts),'holds':holds,'results':details}
dbpath=N/'accounting/budget.sqlite'
with sqlite3.connect('file:'+str(dbpath)+'?mode=ro',uri=True) as db:
    out['accounting']={'accounted_cny':db.execute('select coalesce(sum(charge),0) from calls').fetchone()[0],
        'call_statuses':dict(db.execute('select status,count(*) from calls group by status')),
        'total_limit':db.execute("select amount from limits where name='total'").fetchone()[0]}
usage=shutil.disk_usage(N);out['disk_free_gib']=round(usage.free/1024**3,1)
mem=dict(line.split(':',1) for line in Path('/proc/meminfo').read_text().splitlines())
out['memory_available_gib']=round(int(mem['MemAvailable'].split()[0])/1024**2,1)
print(json.dumps(out,ensure_ascii=False))
