from pathlib import Path
import collections,json,sys
N=Path('/data/share/lizh639/kam-yz-engineering-rerun-20261029')
sys.path.insert(0,str(N));from dispatch import read
result=[]
for key,row in read(N/'queue-state.json')['rows'].items():
    if row['stage'] not in ['scored','engineering_failure','budget_held']:continue
    root=Path(row.get('release_root',str(N)));d=root/'environments'/row['benchmark']/'runs/suz'/row['task'];v=read(d/'result.json')
    if isinstance(v.get('official_score'),(int,float)) and v['official_score']>=1:continue
    errors=collections.Counter();f=d/'agent.jsonl'
    if f.exists():
        for line in f.read_text().splitlines():
            try:e=json.loads(line)
            except ValueError:continue
            if e.get('event') in ['role_protocol_rejected','solver_protocol_rejected','hld_critic_protocol_exit']:
                errors[e['event']+': '+str(e.get('reason',e.get('error','')))[:500]]+=1
    result.append({'job':key,'task':row['task'],'benchmark':row['benchmark'],'queue':row['stage'],'result':v,'protocol_errors':errors})
print(json.dumps(result))
