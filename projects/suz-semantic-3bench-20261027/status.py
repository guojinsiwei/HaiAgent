"""Read-only queue, source and paid-role telemetry; never print model contents/keys."""
import collections,json,sqlite3,time
from pathlib import Path
R=Path(__file__).resolve().parent
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
def main():
    state=read(R/'status.json');jobs=read(R/'jobs.json');groups={}
    from run_job import output
    for b in ['osworld','webarena_verified','androidworld']:
        rows=[]
        for j in jobs:
            if j['benchmark']!=b:continue
            p=output(j);result=read(p/'result.json');worker=read(p/'worker-status.json');deploy=read(p/'deployment.json');controller=read(p/'controller.json')
            if not p.exists():continue
            calls={}
            try:
                for line in (p/'cost-ledger.jsonl').read_text().splitlines():
                    e=json.loads(line);calls[e['id']]=e
            except (OSError,ValueError):pass
            roles=collections.Counter(e['role'] for e in calls.values())
            rows.append(dict(task=j['task'],stage=worker.get('stage') or deploy.get('stage') or deploy.get('status'),score=result.get('official_score'),
                error=result.get('error') or result.get('grading_error') or worker.get('error') or deploy.get('error'),
                calls=len(calls),roles=dict(roles),cost_cny=round(sum(e['charge_cny'] for e in calls.values()),6),
                controller_version=controller.get('version'),role_errors=len(controller.get('roleErrors',[])),output=str(p)))
        groups[b]=dict(planned=50,attempted=len(rows),model_started=sum(r['calls']>0 for r in rows),scored=sum(r['score'] is not None for r in rows),
            recent=rows[-10:],gated=read(R/'gates'/(b+'.json')).get('passed',False))
    budget={};p=R/'accounting/budget.sqlite'
    if p.exists():
        db=sqlite3.connect('file:'+str(p)+'?mode=ro',uri=True)
        budget=dict(accounted_cny=db.execute('SELECT coalesce(sum(charge),0) FROM calls').fetchone()[0],
            requests=db.execute('SELECT count(*) FROM calls').fetchone()[0],by_role=db.execute('SELECT role,count(*),sum(charge) FROM calls GROUP BY role').fetchall());db.close()
    print(json.dumps(dict(checked_at=time.time(),queue=state,benchmarks=groups,budget=budget),indent=2))
if __name__=='__main__':main()
