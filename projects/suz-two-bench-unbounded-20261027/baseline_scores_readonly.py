from pathlib import Path
import json,datetime,collections,math
P=Path('/data/share/lizh639');Q=P/'suz-two-bench-unbounded-20261027';M=P/'gui-methods-3x80-20261026/opencua-r1'
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
jobs=read(Q/'comparison-jobs.json');rows=read(Q/'queue-state.json')['rows'];over=read(Q/'control/run-root-overrides.json')
out={'checked_at':datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),'groups':{},'exceptions':[]}
for i,j in enumerate(jobs):
    m=j['method'];b=j['benchmark'];t=str(j['task'])
    if m=='suz':continue
    row=rows[str(i)];root=Path(over.get(m+'/'+b+'/'+t,{}).get('root',M))
    d=Path(row['source']) if row.get('stage')=='reused' and row.get('source') else root/'environments'/b/m/'runs'/m/t
    r=read(d/'result.json');score=r.get('official_score');valid=isinstance(score,(int,float)) and math.isfinite(score)
    g=out['groups'].setdefault(m+'/'+b,{'planned':0,'official_scored':0,'passed':0,'stages':{},'queue_passed':0})
    g['planned']+=1;g['official_scored']+=valid;g['passed']+=valid and score>=1;g['queue_passed']+=row.get('score',0)>=1
    s=row['stage'];g['stages'][s]=g['stages'].get(s,0)+1
    if s not in ('scored','reused') or not valid or score!=row.get('score'):
        out['exceptions'].append({'job':i,'method':m,'benchmark':b,'task':t,'stage':s,'official_score':score,'queue_score':row.get('score'),'agent_status':r.get('agent_status'),'path':str(d),'remaining_cny':row.get('remaining_cny')})
print(json.dumps(out))
