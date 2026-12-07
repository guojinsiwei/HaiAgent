from pathlib import Path
import json,collections,sys
def read(p):
 try:return json.loads(p.read_text())
 except:return {}
if sys.argv[-1]=='new':
 b=Path('/mnt/data3/surf3/osworld-migration-20261112/home/osworld-v2-batch-20261111')
 for m in ['vlaa_gui','agent_s3','adas','aflow']:
  r=b/'four-methods-20261112'/m;ps=[]
  for d in ['runs','cases']:
   ps+=list((r/d).rglob('result.json'))
  good=[(p,read(p)) for p in ps if read(p).get('effective') is True]
  print('RESULTS',m,'all',len(ps),'valid',len(good),'success',sum(x.get('score')==1 for p,x in good),'paths',[str(p.relative_to(r)) for p,x in good]);print('REALPATH',m,str(r.resolve()))
else:
 b=Path('/data/share/lizh639')
 for name in ['adas-gui-live-20261109','aflow-gui-live-20261110']:
  rows=[]
  for q in (b/name/'runs/osworld_verified/evaluations').glob('*/*/*/repeat-*/*/search-result.json'):
   d=read(q);p=Path(d.get('official_result',str(q.parent/'result.json')));retries=sorted(q.parent.glob('engineering-recovery/*/result.json'));good=[z for z in retries if read(z).get('status')=='completed' and not read(z).get('error')];v=read(good[-1] if good else p)
   if v.get('status')=='completed' and not v.get('error') and type(v.get('official_score')) in (int,float):rows.append(v)
  print('RESULTS',name,'valid',len(rows),'success',sum(x['official_score']==1 for x in rows))
