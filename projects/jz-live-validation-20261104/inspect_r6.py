from pathlib import Path
import json,sqlite3
R=Path(__file__).resolve().parent
def read(p):return json.loads(p.read_bytes()) if p.exists() else None
with sqlite3.connect('file:'+str(R/'budget.sqlite')+'?mode=ro',uri=True) as db:
    budget=[dict(bucket=b,status=s,calls=n,cny=c) for b,s,n,c in db.execute('select bucket,status,count(*),sum(charge) from calls group by bucket,status')]
    occupied=db.execute('select sum(charge) from calls').fetchone()[0]
reg=read(R/'registry-r6/experience-store.json')
candidate=[]
def stable(x):return json.dumps(x,sort_keys=True)
for v in reg['versions'].values():
    if not v['parent']:continue
    parent=reg['versions'][v['parent']]
    a={n['id']:n for n in parent['workflow']['nodes']};b={n['id']:n for n in v['workflow']['nodes']}
    changed=[dict(id=k,before=a.get(k),after=b.get(k)) for k in sorted(a.keys()|b.keys()) if stable(a.get(k))!=stable(b.get(k))]
    candidate.append(dict(id=v['id'],changes=changed,quarantined=v['quarantined']))
worker=read(R/'workflow-evaluation-r6/worker/background-state.json')
jobs=[]
if worker:
    for j in worker['jobs'].values():
        attempts=[]
        for a in j.get('attempts',[]):
            result=read(Path(a['output_dir'])/'result.json') or {}
            attempts.append(dict(case=a['case_id'],arm=a['arm'],status=a['status'],cost=a.get('cost_cny'),score=result.get('official_score'),agent_status=result.get('agent_status')))
        jobs.append(dict(id=j['id'],candidate=j['candidate_id'],status=j['status'],reason=j.get('reason'),attempts=attempts))
result=dict(budget=budget,occupied_cny=occupied,remaining_cny=10-occupied,active=reg['active'],generation=read(R/'workflow-efficiency-r6/result.json'),candidates=candidate,jobs=jobs)
(R/'r6-progress.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps(result,ensure_ascii=False))
