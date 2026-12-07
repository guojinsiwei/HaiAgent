"""Read-only live progress and cost accounting, including incomplete attempts."""
from pathlib import Path
import json,time
R=Path(__file__).resolve().parent
def read(path,default=None):
    try:return json.loads(path.read_text())
    except (FileNotFoundError,json.JSONDecodeError):return default
protocol=read(R/'ready.json');rows=[]
for spec in protocol['tasks']:
    task=spec['task'];row=read(R/'state'/f'{task}.json',dict(task=task,phase='queued'))
    receipts=list((R/'jobs'/('thld-'+task)).glob('*/agent/thld/requests.jsonl'))
    if receipts:
        calls={}
        for line in receipts[0].read_text().splitlines():
            try:call=json.loads(line)
            except json.JSONDecodeError:continue
            calls[call['id']]=call
        row.update(requests=len(calls),tokens=sum(c.get('tokens',c.get('reservedTokens',0)) for c in calls.values()),
            accounted_microcny=sum(c.get('costMicroCny',c.get('reservedMicroCny',0)) for c in calls.values()),
            unsettled_requests=sum(c.get('status')!='settled' for c in calls.values()))
        result=read(receipts[0].parent/'result.json',{})
        row.update(agent_status=result.get('status'),agent_error=result.get('error'),tools=result.get('usage',{}).get('tools'))
    rows.append(row)
print(json.dumps(dict(time=time.time(),total=89,phase=read(R/'progress.json',{}).get('phase'),
    finished=sum(x['phase']=='finished' for x in rows),passed=sum(str(x.get('reward')) in ('1','1.0') for x in rows),
    accounted_microcny=sum(x.get('accounted_microcny',0) for x in rows),rows=rows),indent=2))
