from pathlib import Path
import json,os,sqlite3
R=Path(__file__).resolve().parent
def read(p):return json.loads(p.read_bytes()) if p.is_file() else None
report={'study':read(R/'live-status.json'),'launch':read(R/'launch.json'),'tasks':[],'accounting':[]}
selection=read(R/'selection.json')
if selection:report['selected_tasks']=[{'id':t['id'],'instruction':t['instruction']} for t in selection['tasks']]
pid=(report['launch'] or {}).get('pid')
try:os.kill(pid,0);report['process_alive']=True
except (ProcessLookupError,TypeError):report['process_alive']=False
if (R/'budget.sqlite').exists():
    with sqlite3.connect('file:'+str(R/'budget.sqlite')+'?mode=ro',uri=True) as db:
        report['accounting']=[{'status':s,'calls':n,'cny':c} for s,n,c in db.execute('select status,count(*),sum(charge) from calls group by status')]
for task in sorted(R.glob('task-*')):
    if not task.is_dir():continue
    row={'directory':task.name,'result':read(task/'result.json'),'learning':read(task/'collaboration-learning/status.json'),
         'main_entries':len(list((task/'main-workflow-traces').glob('F*'))),'frozen_entries':len(list(task.glob('frozen-F*')))}
    logs=task/'cost-ledger.jsonl'
    if logs.exists():
        calls={x['id']:x for x in [json.loads(l) for l in logs.read_text().splitlines() if l.strip()]}
        row['actual_requests']=len(calls);row['calls_by_role']={}
        for value in calls.values():
            role=value.get('role','unknown');row['calls_by_role'][role]=row['calls_by_role'].get(role,0)+1
    controller=read(task/'controller.json')
    if controller:
        row['controller']={k:controller.get(k) for k in ('step','current','halted')}
        row['main_workflow']={k:(controller.get('mainWorkflowExecution') or {}).get(k) for k in ('status','cursor','reason','steps','role_calls','solver_calls')}
    report['tasks'].append(row)
registry=read(R/'registry/experience-store.json')
if registry:
    report['registry']={'active':registry['active'],'versions':len(registry['versions']),'proposals':len(registry['proposals']),
                        'experiences':len(registry['experience_records']),'reports':len(registry['reports'])}
report['phase2']={}
for name in ('learning-recovery-r2b','validation-source-task2'):
    folder=R/name
    if folder.exists():
        report['phase2'][name]={'result':read(folder/'result.json'),'learning':read(folder/'collaboration-learning/status.json'),
            'collection':read(folder/'collection-status.json'),'traces':len(list((folder/'main-workflow-traces').glob('F*')))}
reg=read(R/'registry-r2/experience-store.json')
if reg:
    report['registry_r2']={'active':reg['active'],'versions':len(reg['versions']),'proposals':len(reg['proposals']),
        'experiences':len(reg['experience_records']),'reports':len(reg['reports']),
        'candidates':[{'id':v['id'],'parent':v['parent'],'training_tasks':v['training_tasks'],'experiences':len(v['experiences']),
            'workflow_changed':v.get('workflow')!=reg['versions'][v['parent']].get('workflow'),'quarantined':v['quarantined']} for v in reg['versions'].values() if v['parent']]}
(R/'inspection.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(report,ensure_ascii=False))
