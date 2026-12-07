"""Unified original and recovered trials; fixed denominator, no score replacement."""
from pathlib import Path
import json,time
R=Path(__file__).resolve().parent
def read(p,default=None):
    try:return json.loads(p.read_text())
    except (FileNotFoundError,json.JSONDecodeError):return default
progress=read(R/'progress.json',{});rows=[]
for row in progress.get('rows',[]):
    source=Path(row['source']);task=row['task']
    current=read(source/'state'/f'{task}.json')
    if current:row=dict(current,source=str(source))
    files=list((source/'jobs'/('thld-'+task)).glob('*/agent/thld/requests.jsonl'))
    if files:
        calls={}
        for line in files[0].read_text().splitlines():
            try:call=json.loads(line);calls[call['id']]=call
            except (ValueError,KeyError):pass
        row.update(requests=len(calls),tokens=sum(c.get('tokens',c.get('reservedTokens',0)) for c in calls.values()),accounted_microcny=sum(c.get('costMicroCny',c.get('reservedMicroCny',0)) for c in calls.values()),unsettled_requests=sum(c.get('status')!='settled' for c in calls.values()))
        result=read(files[0].parent/'result.json',{})
        row.update(agent_status=result.get('status'),agent_error=result.get('error'),last_request_age=round(time.time()-files[0].stat().st_mtime))
    rows.append(row)
print(json.dumps(dict(time=time.time(),total=89,phase=progress.get('phase'),active=progress.get('active'),pending=progress.get('pending'),finished=sum(x['phase']=='finished' for x in rows),passed=sum(str(x.get('reward')) in ('1','1.0') for x in rows),accounted_microcny=sum(x.get('accounted_microcny',0) for x in rows),rows=rows),indent=2))
