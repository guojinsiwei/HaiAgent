from pathlib import Path
import importlib.util,json,time,sqlite3
N=Path('/data/share/lizh639/kam-repair-run-20261029');M=N.parent/'kam-matched100-20261029'
spec=importlib.util.spec_from_file_location('repair',N/'repair_dispatch.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
def read(p):return json.loads(p.read_text())
proc=read(N/'dispatch-process.json');assert mod.identity(proc['pid'])==proc['start_ticks']
jobs=read(N/'jobs.json');plan=read(N/'repair-plan.json');rows=[]
for r in plan['selected']:
    j=jobs[r['job']];room,total=mod.remaining(j)
    rows.append({'job':r['job'],'benchmark':j['benchmark'],'task':j['task'],'remaining_cny':room,'original_score':read(Path(r['prior_result'])).get('official_score')})
before=read(N/'history/main-queue-at-launch.json')['rows'];current=read(M/'queue-state.json')['rows']
original_live=[k for k,r in before.items() if r.get('stage')=='running']
still_alive=[k for k in original_live if mod.alive(before[k])]
ended=[{'job':k,'current_stage':current.get(k,{}).get('stage')} for k in original_live if k not in still_alive]
print(json.dumps({'time':time.time(),'dispatcher_alive':True,'selected':rows,'original_running_at_launch':len(original_live),'still_alive':len(still_alive),'ended_since_launch':ended,'total_remaining_cny':total,'repair_status':read(N/'status.json'),'main_concurrency':read(M/'control/concurrency.json')}))
