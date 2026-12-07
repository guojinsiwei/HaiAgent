"""Compact read-only progress collection for the isolated CM study."""
from pathlib import Path
from datetime import datetime,timezone
import json,sqlite3,os,argparse

r=Path(__file__).resolve().parent
parser=argparse.ArgumentParser();parser.add_argument('--revision',default='r3')
revision=parser.parse_args().revision
assert revision.isalnum()
read=lambda p:json.loads(p.read_bytes()) if p.exists() else None
state=read(r/f'background-work-{revision}/background-state.json')
registry=read(r/f'registry-{revision}/experience-store.json')
budget=[]
if (r/'budget.sqlite').exists():
    with sqlite3.connect('file:'+str(r/'budget.sqlite')+'?mode=ro',uri=True) as db:
        budget=[{'bucket':row[0],'status':row[1],'requests':row[2],'accounted_cny':row[3]}
                for row in db.execute('select bucket,status,count(*),sum(charge) from calls group by bucket,status')]
lock=read(r/f'background-work-{revision}/.worker.lock');alive=False
if lock:
    try:os.kill(lock['pid'],0);alive=True
    except ProcessLookupError:pass
jobs=[]
for job in (state or {}).get('jobs',{}).values():
    row={k:job.get(k) for k in ('id','candidate_id','status','reason','report_id','coverage')}
    row['attempts']=[]
    for attempt in job['attempts']:
        entry={k:attempt.get(k) for k in ('case_id','arm','task_level','status','calls','cost_cny')}
        out=Path(attempt['output_dir'])
        entry['gate']=read(out/'gate.json')
        rows=[]
        if (out/'cost-ledger.jsonl').exists():
            rows=[json.loads(line) for line in (out/'cost-ledger.jsonl').read_text().splitlines() if line.strip()]
            rows=list({x['id']:x for x in rows}.values())
        entry['actual_requests_so_far']=len(rows)
        if (out/'transport-events.jsonl').exists():
            events=[json.loads(line) for line in (out/'transport-events.jsonl').read_text().splitlines() if line.strip()]
            entry['last_transport']={k:events[-1].get(k) for k in ('phase','role','time')} if events else None
        row['attempts'].append(entry)
    jobs.append(row)
repair=read(r/'learning-r2/collaboration-learning/repair-status.json')
if repair:
    repair={k:repair.get(k) for k in ('status','reason','message','error_type','protocol_repaired')}
learning_transport=None
p=r/'learning-r2/transport-events.jsonl'
if p.exists():
    rows=[json.loads(line) for line in p.read_text().splitlines() if line.strip()]
    learning_transport={k:rows[-1].get(k) for k in ('phase','role','time')} if rows else None
result={'collected_at':datetime.now(timezone.utc).isoformat(),'release':'CM','revision':revision,'worker_running':alive,
  'runtime_sha256':registry['runtime_sha256'] if registry else None,
  'total_budget_cny':10,'budget':budget,
  'settled_cny':sum(x['accounted_cny'] for x in budget if x['status']=='settled'),
  'reserved_cny':sum(x['accounted_cny'] for x in budget if x['status']!='settled'),
  'learning_repair':repair,'learning_last_transport':learning_transport,
  'active_version':registry['active'] if registry else None,
  'active_experiences':len(registry['versions'][registry['active']]['experiences']) if registry else None,
  'published_candidates':sum(x['action']=='promote' for x in registry['history']) if registry else 0,
  'jobs':jobs}
(r/'live-status.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(result,ensure_ascii=False))
