"""Read-only compact progress; no model text, credentials or screenshots printed."""
from pathlib import Path
import json,os,sqlite3
R=Path(__file__).resolve().parent
def read(name):
    path=R/name
    return json.loads(path.read_bytes()) if path.exists() else None
launch=read('launch.json');alive=False
if launch:
    try:os.kill(launch['pid'],0);alive=True
    except ProcessLookupError:pass
accounting=[]
if (R/'budget.sqlite').exists():
    with sqlite3.connect('file:'+str(R/'budget.sqlite')+'?mode=ro',uri=True) as db:
        accounting=[{'status':s,'calls':n,'cny':c} for s,n,c in db.execute('select status,count(*),sum(charge) from calls group by status')]
completed=[];requests=[]
for folder in sorted(R.glob('train-*')):
    if not folder.is_dir():continue
    result=folder/'result.json'
    if result.exists():
        data=json.loads(result.read_bytes());completed.append({key:data.get(key) for key in ('task_id','official_score','model_requests','total_accounted_cny','wall_seconds','outcome_kind','agent_status')})
    responses=folder/'model-responses.jsonl'
    if responses.exists():
        for line in responses.read_text().splitlines():
            try:row=json.loads(line)
            except json.JSONDecodeError:continue
            requests.append({'task':folder.name,'id':row['id'],'role':row['role'],'reasoning_effort':row.get('reasoning_effort')})
current=[]
for prefix in sorted(R.glob('train-*/main-workflow-traces/*/main-prefix.jsonl')):
    for line in prefix.read_text().splitlines():
        try:row=json.loads(line)
        except json.JSONDecodeError:continue
        if row.get('status')=='started':current.append({'task':prefix.parents[2].name,'frame':prefix.parent.name,'role':row['role'],'reasoning_effort':row['payload'].get('reasoning_effort')})
retained=read('retained-reservations.json') or {'records':[]}
unknown=[{'id':row['reservation']['id'],'role':row['reservation']['role'],'cny':row['retained_cny'],
          'classification':row['classification']} for row in retained['records']]
print(json.dumps({'alive':alive,'launch':launch,'status':read((launch or {}).get('status_file','live-status.json')),'accounting':accounting,
    'retained_unknown_reservations':unknown,
    'completed_training':completed,'returned_requests':requests[-12:],'latest_started_requests':current[-8:]},ensure_ascii=False,indent=2))
