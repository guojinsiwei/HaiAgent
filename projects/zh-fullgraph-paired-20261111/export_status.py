"""Read-only experiment audit; never schedules work or requests models."""
from pathlib import Path
from collections import Counter
import hashlib,json,time

R=Path(__file__).resolve().parent
def read(path):
    return json.loads(path.read_text()) if path.exists() else None
def lines(path):
    if not path.exists():return []
    result=[]
    for line in path.read_text().splitlines():
        try:result.append(json.loads(line))
        except ValueError:pass  # a live writer may have an incomplete final line
    return result

report={'at':time.time(),'read_only':True,'groups':{}}
activation=read(R/'ACTIVATION-v2.json') or read(R/'ACTIVATION.json')
release=Path(activation.get('release',str(R)))
lock=read(release/'source-lock.json')
report['executor_release']=str(release)
report['source_lock_matches']=all(hashlib.sha256((release/p).read_bytes()).hexdigest()==h for p,h in lock['files'].items())
for arm in ('A','B'):
    for bench in ('osworld_verified','webarena_verified'):
        key=arm+'/'+bench;root=R/arm/bench;p=read(root/'progress.json') or {}
        ident=(activation or {}).get('coordinators',{}).get(key,{})
        stat=Path('/proc',str(ident.get('pid',-1)),'stat')
        alive=stat.exists() and stat.read_text().split()[21]==ident.get('starttime')
        row={'coordinator_alive':alive,'state':p.get('state'),'phase':p.get('phase'),
             'active':len(p.get('active',[])),'valid':p.get('valid'),'successes':p.get('successes'),
             'blocked':p.get('blocked'),'version_id':p.get('version_id'),
             'updates':len(p.get('updates',[])),'waiting_dependency':len(p.get('waiting_dependency',[])),
             'cases':[]}
        for case in sorted((root/'cases').glob('*/*')):
            episode=case/'episode';events=lines(episode/'agent.jsonl')
            execution=read(case/'execution.json') or {}
            roles=Counter(str(e.get('role')) for e in events if e.get('event')=='main_workflow_model_call')
            ops=Counter(str(e.get('type')) for e in events if e.get('event')=='main_workflow_host_operation')
            ipc=Counter()
            for request in (episode/'method-ipc').glob('*.request.json'):
                try:op=read(request).get('op')
                except ValueError:continue
                response=request.with_name(request.name.replace('.request.','.response.'))
                if response.exists() and (read(response) or {}).get('ok'):ipc[op]+=1
            result=read(episode/'result.json')
            row['cases'].append({'task_id':case.name,'phase':case.parent.name,'case':str(case),
                'executor_release':execution.get('executor_release',str(R)),
                'model_responses':len(lines(episode/'model-responses.jsonl')),'roles':dict(roles),'operations':dict(ops),
                'initial_screenshot':(episode/'initial.png').exists(),
                'dispatch_receipts':len(list(episode.glob('dispatch-receipt-*.png'))),
                'completed_browser_ipc':dict(ipc),
                'status':read(episode/'status.json'),'result':result,
                'adapter_close_error':read(episode/'adapter-close-error.json'),
                'non_model_stop':read(episode/'non_model_stop.json')})
        report['groups'][key]=row
print(json.dumps(report,ensure_ascii=False,indent=2))
