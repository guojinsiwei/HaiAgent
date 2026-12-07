from pathlib import Path
import json,time
b=Path('/data/share/lizh639')
def read(p):
 try:return json.loads(p.read_text())
 except:return {}
def usage(p):
 seen=set();i=o=c=0
 if not p.exists():return None
 for s in p.read_text().splitlines():
  try:x=json.loads(s)
  except:continue
  if x.get('status')!='settled':continue
  key=x.get('shared_id') or x.get('id')
  if key in seen:continue
  seen.add(key);u=x.get('usage',{});i+=u.get('prompt_tokens',0);o+=u.get('completion_tokens',0);c+=1
 return dict(input=i,output=o,calls=c)
def emit(method,p,task,extra={}):
 r=read(p);score=r.get('official_score')
 if r.get('status')!='completed' or r.get('error') or type(score) not in (int,float):return
 u=usage(p.parent/'cost-ledger.jsonl')
 if u is None:return
 print(json.dumps(dict(method=method,task=task,score=score,path=str(p),**u,**extra)),flush=True)
for m in ['vlaa_gui','agent_s3']:
 for p in (b/'frozen-baselines-20261109/cases/osworld_verified'/m).glob('*/result.json'):
  retries=sorted(p.parent.glob('engineering-recovery/*/result.json'))
  good=[q for q in retries if read(q).get('status')=='completed' and not read(q).get('error')]
  emit(m,good[-1] if good else p,p.parent.name)
for root,m in [('adas-gui-live-20261109','adas'),('aflow-gui-live-20261110','aflow')]:
 for p in (b/root/'runs/osworld_verified/evaluations').glob('*/*/*/repeat-*/*/search-result.json'):
  d=read(p);q=Path(d.get('official_result',str(p.parent/'result.json')))
  retries=sorted(p.parent.glob('engineering-recovery/*/result.json'));good=[z for z in retries if read(z).get('status')=='completed' and not read(z).get('error')]
  emit(m,good[-1] if good else q,d.get('task_id'),{'candidate':d.get('candidate_id'),'repeat':d.get('repeat'),'split':d.get('split')})
for p in (b/'zh-b-fullgraph-reset-20261112/B/osworld_verified/cases').glob('*/*/episode/result.json'):emit('ZHB',p,p.parent.parent.name)
