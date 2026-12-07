from pathlib import Path
import json,time,sqlite3
N=Path('/data/share/lizh639/kam-repair-run-20261029');MAIN=N.parent/'kam-matched100-20261029'
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
def alive(r):
    try:
        s=Path('/proc',str(r['pid']),'stat').read_text().rsplit(')',1)[1].split()
        return s[0] not in ('Z','X') and (r.get('start_ticks') is None or r['start_ticks']==int(s[19]))
    except (OSError,KeyError):return False
out={'time':time.time(),'preflights':{},'repair_status':read(N/'status.json'),'repair_queue':read(N/'queue-state.json'),
    'main_status':read(MAIN/'status.json'),'main_concurrency':read(MAIN/'control/concurrency.json')}
for b,r in read(N/'preflight-processes.json').items():
    log=N/'preflight-logs'/(b+'.log');out['preflights'][b]={'alive':alive(r),'gate':read(N/'gates'/(b+'.json')),'tail':log.read_text()[-1000:] if log.exists() else ''}
out['repair_live']=sum(alive(r) for r in out['repair_queue'].get('rows',{}).values() if r.get('stage')=='running')
if out['repair_queue']:
    out['workers']={}
    for k,r in out['repair_queue']['rows'].items():
        if r.get('stage') not in ('running','engineering_failure','scored','budget_held'):continue
        if not r.get('benchmark'):continue
        d=N/'environments'/r['benchmark']/'runs/suz'/r['task'];cost=d/'cost-ledger.jsonl'
        events=[]
        if cost.exists():
            for l in cost.read_text().splitlines():
                try:events.append(json.loads(l))
                except ValueError:pass
        unique={e['id']:e for e in events}
        out['workers'][k]={'worker':read(d/'worker-status.json'),'deployment_stage':read(d/'deployment.json').get('stage'),
            'result':read(d/'result.json'),'calls':len(unique),'settled_calls':sum(e.get('status')=='settled' for e in unique.values()),
            'log_tail':(N/'logs'/(k+'.log')).read_text()[-700:] if (N/'logs'/(k+'.log')).exists() else ''}
print(json.dumps(out))
