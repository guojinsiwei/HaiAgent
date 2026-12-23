"""Read-only review of pilot budgets and same-task comparison coverage. Never calls a solver."""
import json, subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from collections import Counter,defaultdict
ROOT=Path(__file__).resolve().parent
pilot=json.loads((ROOT.parents[1]/'semantic-audit-20261218/tb2/manifest.json').read_bytes())
program=r"""
from pathlib import Path
from collections import Counter
import json,re,sys
B=Path(BASE)
pil=TRIALS
def read(p):return json.loads(p.read_bytes())
def events(p):
 if p.exists():
  for l in p.read_bytes().splitlines():
   if l.strip():yield json.loads(l)
def keep(r,keys):return {k:r.get(k) for k in keys}
records=[]
for trial in pil:
 live=B/trial
 d=B/trial.split('/')[0]
 t=read(live.parent.parent/'result.json')
 p=read(d/'protocol.json')
 y=next(e for e in events(live/'shared.jsonl') if e.get('event')=='budget_ready')
 prov=list(events(live/'provider-events.jsonl'))
 req=Counter((x.get('requested_model'),x.get('endpoint')) for x in prov if x.get('event')=='request')
 identity=Counter(tuple(x.get(k) for k in ('returned_model','model_version','model_snapshot','system_fingerprint')) for x in prov if x.get('event')=='llm_identity')
 records.append(dict(trial=trial, checksum=t['task_checksum'],version=read(live/'loaded-candidate.json')['method'],
  protocol=keep(p,['model','endpoint','reasoning_effort','thinking','temperature','provider_group','provider_billed_output_reservation_tokens','budget']),
  measured=keep(y,['requests','tools','seconds','estimatePeakCny']),
  physical=[[*k,v] for k,v in req.items()], identity=[[*k,v] for k,v in identity.items()]))
batches=[]
for d in sorted(B.iterdir()):
 if not d.is_dir() or not re.search('tb2|terminal.?bench|recuris|taco|delta|hld|longcli',d.name,re.I): continue
 if re.search('swe|appworld',d.name,re.I):continue
 p=read(d/'protocol.json') if (d/'protocol.json').is_file() else {}
 r=read(d/'admissions.json') if (d/'admissions.json').is_file() else {}
 if not isinstance(r,dict):r={}
 rows=r.get('rows',[])
 batches.append(dict(batch=d.name,model=p.get('model'),status=dict(Counter((str(e.get('arm'))+' '+str(e.get('state'))) for e in rows)),has_jobs=(d/'jobs').is_dir()))
print(json.dumps(dict(batches=batches,records=records)))
"""
def fetch(server):
 wz=server=='wz7'
 ssh=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12','-J','jumpServer']
 ssh+=['research-host-1'] if wz else ['surf3-new']
 base='/data/share/lizh639' if wz else '/mnt/data3/surf3'
 payload=program.replace('BASE',repr(base)).replace('TRIALS',repr([] if wz else [r['trial'] for r in pilot]))
 raw=subprocess.run(ssh+['python3 -B -'],input=payload.encode(),stdout=subprocess.PIPE,check=True,timeout=120).stdout
 return json.loads(raw)
if __name__=='__main__':
 hosts=['surf3','wz7']
 with ThreadPoolExecutor(max_workers=2) as pool:obs=dict(zip(hosts,pool.map(fetch,hosts)))
 result=[]
 for p,r in zip(pilot,obs['surf3']['records'],strict=True):
  assert all(p[k]==r[k] for k in ['trial','version','checksum'])
  result.append({**r, 'task':p['task'],'method':p['method']})
 (ROOT/'pilot_limits.json').write_text(json.dumps(result,ensure_ascii=False,indent=1),encoding='utf-8')
 (ROOT/'batches.json').write_text(json.dumps({k:obs[k]['batches'] for k in obs},ensure_ascii=False,indent=1),encoding='utf-8')
 for key in ['protocol','measured']: print(key,Counter(json.dumps(r[key]) for r in result))
 for key in ['physical','identity']:print(key,Counter(tuple(y[:-1]) for r in result for y in r[key]))

