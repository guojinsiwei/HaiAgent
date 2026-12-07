from pathlib import Path
import json,sqlite3,collections
R=Path(__file__).resolve().parent
def read(p):return json.loads(p.read_bytes()) if p.exists() else None
report={'budget_limit_cny':10,'phases':{},'registries':{}}
with sqlite3.connect('file:'+str(R/'budget.sqlite')+'?mode=ro',uri=True) as db:
    report['budget']=[{'bucket':b,'status':s,'calls':n,'cny':c} for b,s,n,c in db.execute('select bucket,status,count(*),sum(charge) from calls group by bucket,status')]
    report['occupied_cny']=db.execute('select sum(charge) from calls').fetchone()[0]
for name in ('learning-recovery-r2b','learning-recovery-r3','learning-recovery-r4','validation-source-task2','validation-source-task2-enforce'):
    d=R/name
    if not d.exists():continue
    row={'result':read(d/'result.json'),'learning':read(d/'collaboration-learning/status.json'),'traces':len(list((d/'main-workflow-traces').glob('F*')))}
    if (d/'cost-ledger.jsonl').exists():
        calls={v['id']:v for v in [json.loads(l) for l in (d/'cost-ledger.jsonl').read_text().splitlines() if l.strip()]}
        row['calls']=len(calls);row['roles']=dict(collections.Counter(v['role'] for v in calls.values()))
    report['phases'][name]=row
for label in ('r2','r3','r4'):
    reg=read(R/('registry-'+label)/'experience-store.json')
    if not reg:continue
    report['registries'][label]={'active':reg['active'],'versions':len(reg['versions']),'proposals':len(reg['proposals']),'reports':len(reg['reports']),
      'candidates':[{'id':v['id'],'policy_id':v['policy_id'],'experiences':len(v['experiences']),'training_tasks':v['training_tasks'],
      'workflow_changed':v.get('workflow')!=reg['versions'][v['parent']].get('workflow'),'quarantined':v['quarantined']} for v in reg['versions'].values() if v['parent']]}
(R/'phase-progress.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'budget':report['budget'],'occupied_cny':report['occupied_cny'],'registries':report['registries'],
    'phases':{k:{'learning_status':(v['learning'] or {}).get('status'),'calls':v.get('calls'),'traces':v['traces'],
        'result_status':(v['result'] or {}).get('status'),'official_score':(v['result'] or {}).get('official_score')} for k,v in report['phases'].items()}},ensure_ascii=False))
