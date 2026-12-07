"""Read-only status of this fresh six-task pilot; never restarts workers."""
from pathlib import Path
import base64,json,subprocess,sys
R=Path(__file__).resolve().parent
remote=r'''
from pathlib import Path
import collections,json
r=Path('/mnt/data3/surf3/t-hld-v053-loop6-cap400-20261201');rows=[]
for spec in json.loads((r/'ready.json').read_text())['tasks']:
 task=spec['task'];sp=r/'state'/(task+'.json');state=json.loads(sp.read_text()) if sp.exists() else {'phase':'pending'}
 ds=list((r/'jobs'/('thld-'+task)).glob('*/agent/thld'));row=dict(task=task,state=state,model_requests=0,settled=0,known_tokens=0)
 if ds:
  d=ds[0];rp=d/'requests.jsonl';events=[]
  if rp.exists():
   for line in rp.read_text().splitlines():
    try:events.append(json.loads(line))
    except json.JSONDecodeError:pass
  reserved=[e for e in events if e.get('event')=='reserved'];settled=[e for e in events if e.get('event')=='settled']
  row.update(model_requests=len(reserved),settled=len(settled),known_tokens=sum(e.get('tokens',0) for e in settled),
   unknown=sum(e.get('status')=='unknown' for e in settled),roles=dict(collections.Counter(e.get('role') for e in reserved)),
   latest_finish=settled[-1].get('finish') if settled else None)
  ep=d/'events.jsonl'
  if ep.exists():
   obs=[]
   for line in ep.read_text().splitlines():
    try:obs.append(json.loads(line))
    except json.JSONDecodeError:pass
   row['tool_observations']=sum(e.get('type')=='observation' for e in obs)
  cf=d/'effective-config.json'
  if cf.exists():
   c=json.loads(cf.read_text());row['limits']=c['limits'];row['model']={k:c['model'].get(k) for k in ['provider','model','api','baseURL','temperature','thinking','contextWindow']}
  f=d/'result.json'
  if f.exists():
   v=json.loads(f.read_text());row.update(method_status=v['status'],stop_reason=v.get('stopReason'))
  rec=d/'recovery.jsonl'
  if rec.exists():
   logs=[json.loads(s) for s in rec.read_text().splitlines() if s.strip()];row['recoveries']=dict(attempts=len(logs),committed=sum(x.get('committed',False) for x in logs))
 rows.append(row)
print(json.dumps(dict(progress=json.loads((r/'progress.json').read_text()) if (r/'progress.json').exists() else None,rows=rows)))
'''
host=r'''
from pathlib import Path
import base64,json,shlex,subprocess
r=Path('/mnt/data3/surf3/t-hld-v053-loop6-cap400-20261201');launch=json.loads((r/'launch.json').read_text());p=Path('/proc')/str(launch['pid'])
identity=dict(launch=launch,alive=False)
if p.exists():
 argv=(p/'cmdline').read_bytes().replace(b'\0',b' ').decode();ticks=(p/'stat').read_text().split()[21]
 identity.update(alive=ticks==launch['start_ticks'] and str(r/'coordinator.py') in argv,argv=argv)
cmd=['docker','run','--rm','--network','none','--entrypoint','python3','--mount',f'type=bind,src={r},dst={r},readonly','alexgshaw/qemu-alpine-ssh:20251031','-c',CODE]
q=subprocess.run(cmd,capture_output=True,text=True,timeout=60);assert q.returncode==0,q.stderr[-1000:]
out=json.loads(q.stdout);out.update(identity=identity,ready=json.loads((r/'ready.json').read_text()),entry_verify=json.loads((r/'ENTRY-VERIFY.json').read_text()))
print(json.dumps(out))
'''
source='CODE='+repr(remote)+'\n'+host
cmd='python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode(source.encode()).decode()+'\'))"'
p=subprocess.run(['ssh','-T','-o','BatchMode=yes','surf3-new',cmd],capture_output=True,text=True,timeout=90)
if p.returncode:raise RuntimeError(p.stderr[-1500:])
data=json.loads(p.stdout)
(R/'LAST-STATUS.json').write_text(json.dumps(data,indent=2),encoding='utf-8')
(R/'ready.json').write_text(json.dumps(data['ready'],indent=2),encoding='utf-8')
if '--compact' in sys.argv:
 print(json.dumps(dict(coordinator_alive=data['identity']['alive'],active=data['progress']['active'],pending=data['progress']['pending'],
  rows=[dict(task=r['task'],phase=r['state']['phase'],requests=r['model_requests'],responses=r['settled'],tools=r.get('tool_observations',0),
   unknown=r.get('unknown',0),maxRequests=r.get('limits',{}).get('maxRequests'),reward=r['state'].get('reward'),failure=r['state'].get('engineering_failure')) for r in data['rows']]),ensure_ascii=False))
else:print(json.dumps({k:v for k,v in data.items() if k not in ['ready','entry_verify']},ensure_ascii=False))
