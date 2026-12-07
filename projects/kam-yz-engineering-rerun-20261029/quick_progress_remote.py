from pathlib import Path
import collections,datetime,json,sys
N=Path('/data/share/lizh639/kam-yz-engineering-rerun-20261029');P=N.parent
sys.path.insert(0,str(N));from dispatch import read,live
roots=[P/n for n in ['kam-matched100-20261029','kam-repair-run-20261029','kam-stability-rollout-20261029',N.name]]
queues={r.name:read(r/'queue-state.json').get('rows',{}) for r in roots};counts={};historical={};faults=[]
for i,j in enumerate(read(N/'jobs.json')):
    attempts=[]
    for r in roots:
        q=queues[r.name].get(str(i));out=Path(q.get('release_root',str(r))) if q else r
        d=out/'environments'/j['benchmark']/'runs/suz'/j['task'];v=read(d/'result.json')
        if q or d.exists():attempts.append((q,v,read(d/'deployment.json')))
    scores=[v.get('official_score') for q,v,d in attempts if isinstance(v.get('official_score'),(int,float))]
    b=j['benchmark'];c=counts.setdefault(b,collections.Counter());h=historical.setdefault(b,collections.Counter())
    c['total']+=1;h['scored']+=bool(scores);h['passed']+=any(s>=1 for s in scores)
    if any(s>=1 for s in scores):state='passed'
    else:
        q,v,d=attempts[-1] if attempts else ({},{},{})
        if q and live(q):state='active'
        elif q and q.get('stage') in ['pending','budget_held']:state=q['stage']
        elif (q and q.get('stage')=='engineering_failure') or d.get('error'):
            state='engineering_failure';faults.append({'benchmark':b,'task':j['task'],'error':d.get('error',v.get('error'))})
        elif scores:state='scored_fail'
        else:state='uncovered'
    c[state]+=1
rates={b:{'passed':c.get('passed',0),'normal_scored':c.get('passed',0)+c.get('scored_fail',0),'success_rate_percent':round(c.get('passed',0)/(c.get('passed',0)+c.get('scored_fail',0))*100,2) if c.get('passed',0)+c.get('scored_fail',0) else None} for b,c in counts.items()}
normal_total=sum(r['normal_scored'] for r in rates.values());passed_total=sum(r['passed'] for r in rates.values())
rates['overall']={'passed':passed_total,'normal_scored':normal_total,'success_rate_percent':round(passed_total/normal_total*100,2) if normal_total else None}
print(json.dumps({'success_rate_definition':'success / normal scored; excludes engineering and budget stops, unique task latest state','success_rates':rates,'checked_at':datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),'current':counts,'historical_scored':historical,'faults':faults,'scheduler':read(N/'status.json')}))
