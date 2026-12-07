"""Read-only failure census; do not output configuration secrets."""
from pathlib import Path
import json,collections,datetime
N=Path('/data/share/lizh639/kam-stability-rollout-20261029')
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
out={'checked_at':datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),'tasks':[]}
jobs=read(N/'jobs.json');queue=read(N/'queue-state.json')
for i,j in enumerate(jobs):
    d=N/'environments'/j['benchmark']/'runs/suz'/j['task']
    if not d.exists():continue
    result=read(d/'result.json');score=result.get('official_score')
    if isinstance(score,(int,float)) and score>=1:continue
    state=read(d/'controller.json');counts=collections.Counter();rejections=collections.Counter();recent=[]
    a=d/'agent.jsonl'
    if a.exists():
        for line in a.read_text(errors='replace').splitlines():
            try:e=json.loads(line)
            except ValueError:continue
            counts[e.get('event')]+=1
            if e.get('event') in ['role_protocol_rejected','solver_protocol_rejected','hld_critic_protocol_exit','control_recovery','solver_control_yield']:
                msg=e.get('reason',e.get('error',''));rejections[(e.get('role',e['event']),str(msg))]+=1
            recent.append(e)
    row={'job':i,'benchmark':j['benchmark'],'task':j['task'],'queue':queue.get('rows',{}).get(str(i)),
        'result':result,'worker':read(d/'worker-status.json'),'execution':read(d/'execution.json'),
        'step':state.get('step'),'halted':state.get('halted'),'role_errors':state.get('roleErrors',[]),
        'agent_events':dict(counts),'rejections':[{'role':k[0],'reason':k[1],'count':v} for k,v in rejections.items()],
        'last_event_types':[e.get('event') for e in recent[-8:]],'last_file_age_seconds':None}
    dep=read(d/'deployment.json');row['deployment_error']={k:dep[k] for k in ['error','traceback','status','container','container_id'] if k in dep}
    log=N/'logs'/(str(i)+'.log')
    if log.exists() and row['queue'] and row['queue']['stage'] in ['engineering_failure','budget_held']:
        row['log_tail']=log.read_text(errors='replace')[-6500:]
    out['tasks'].append(row)
print(json.dumps(out,ensure_ascii=False))
