from pathlib import Path as P
import sys,os,json,hashlib,importlib,subprocess,collections
D=P('/EXAMPLE_WORKSPACE/rb-clean25-20261225')
H=D.parent/'dr-five25-20261219'
sys.path.insert(0,str(H))
import environment as e
L=e.L
read=e.read
sha=e.sha
def tasks():
 rows={}
 for f in sorted((L/'plans').glob('*.json')):
  z=read(f)
  assert all(sha(P(p))==v for p,v in z['proof'].items())
  for row in z['rows']:
   jobs=[c for c in z['jobs'] if c['row']==row]
   assert len(jobs)==2
   for c in jobs:
    d=L/'runs'/c['job']
    x=read(d/'outcome.json')
    assert x['status']=='scored' and x['score'] in [0,1] and x['task']==row['id']
    assert all(v['requested']==v['returned']=='gpt-6.2-sol' and v['endpoint']=='https://relay.example.invalid/v1/responses' for v in x['versions'])
   rows[row['id']]=row
 assert len(rows)==25
 return rows

import re
def sources():
 train={x.split(':')[0] for x in (e.launch.META['app_data']/'datasets/train.txt').read_text().splitlines()}
 sel={}
 for f in sorted((D.parent/'delta-evo-r10-20261217/runs').glob('*/assignment.json')):
  r=read(f)['row'];d=f.parent;u=read(d/'outcome.json');t=r['id']
  if r['split']!='train' or r['sourceSplit']!='train' or u.get('status')!='scored' or r['benchmark']not in ('swegym','appworld'):continue
  if r['benchmark']=='appworld':assert r['task'] in train
  w=d/'parent/scratch/work/EVO_TASK.md';a=d/'parent/audit/dsh.jsonl'
  if not (w.exists() and a.exists()):continue
  if t not in sel:sel[t]=(w,a)
 return sel
def goal(p):
 return p.read_text().split('\n\nSimulated AppWorld time ')[0].strip()
def manifest():
 sel=sources();rows=tasks();out=[]
 for t,(w,a) in sel.items():
  assert t not in rows and all(t.split('_')[0]!=k.split('_')[0] for k in rows if k.startswith('appworld:'))
  out.append(dict(task=t,role='source',goal=goal(w),trace=sha(a)))
 for f in sorted((L/'plans').glob('*.json')):
  for r in read(f)['rows']:
   paths=[L/'runs'/c['job']/'parent/scratch/work/EVO_TASK.md' for c in read(f)['jobs'] if c['row']==r]
   assert len(paths)==2 and goal(paths[0])==goal(paths[1])
   out.append(dict(task=r['id'],role='target',goal=goal(paths[0])))
 assert len({q['goal']for q in out if q['role']=='source'} & {q['goal']for q in out if q['role']=='target'})==0
 return out
if __name__=='__main__':print(json.dumps(manifest()))
