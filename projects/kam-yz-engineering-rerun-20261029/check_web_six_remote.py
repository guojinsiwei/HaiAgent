"""Read-only post-repair checks: distinguish launch, budget init and real inference."""
from pathlib import Path
import json,sqlite3,time
P=Path('/data/share/lizh639');N=P/'kam-yz-engineering-rerun-20261029';C=P/'kam-yz-login-repair-20261030'
def read(path):
    try:return json.loads(path.read_text())
    except (OSError,ValueError):return {}
receipt=read(N/'history/web-budget-six-resume.json');rows=[]
state=read(N/'queue-state.json')['rows']
with sqlite3.connect('file:'+str(N/'accounting/budget.sqlite')+'?mode=ro',uri=True,timeout=120) as db:
    for key in map(str,receipt['jobs']):
        row=state[key];task=row['task'];out=C/'environments/webarena_verified/runs/suz'/task
        status=read(out/'worker-status.json');cfg=read(out/'run-config.json');deployment=read(out/'deployment.json')
        events=out/'agent/events.jsonl';step=None;last=None
        for path in out.rglob('events.jsonl'):
            try:
                for line in path.read_text().splitlines():
                    event=json.loads(line)
                    if isinstance(event.get('step'),int):step=max(step or 0,event['step'])
                last=max(last or 0,path.stat().st_mtime)
            except (OSError,ValueError):pass
        calls=[dict(status=s,count=c) for s,c in db.execute('select status,count(*) from calls where bucket=? and created>=? group by status',
            ('webarena_verified/suz/'+task,receipt['dispatcher']['started']))]
        result=read(out/'result.json')
        rows.append(dict(task=task,queue_stage=row['stage'],worker_stage=status.get('stage'),
            setup_phase=deployment.get('setup_phase'),budget_cny=cfg.get('budget_cny'),
            shared_budget_cny=cfg.get('shared_budget',{}).get('bucket_limit_cny'),calls_since_resume=calls,
            step=step,last_activity_age_seconds=round(time.time()-last) if last else None,
            error=status.get('error') or deployment.get('error'),official_score=result.get('official_score')))
data=dict(time=time.time(),rows=rows,
    all_entered_model_loop=all(r['budget_cny']==16 and r['calls_since_resume'] for r in rows),
    all_received_model_response=all(r['budget_cny']==16 and any(c['status']=='settled' and c['count']>0 for c in r['calls_since_resume']) for r in rows))
if data['all_received_model_response']:
    (N/'history/web-budget-six-model-entry.json').write_text(json.dumps(data,indent=2))
print(json.dumps(data))
