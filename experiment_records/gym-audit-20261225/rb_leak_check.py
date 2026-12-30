from pathlib import Path as P
import json, collections, re, hashlib
def read(p):return json.loads(P(p).read_bytes())
def sha(b):return hashlib.sha256(b).hexdigest()
def serial(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
plan=read('design.json');pts={x['id']:x for x in plan['points']};pool=read('../bank/frozen.json')['record'];srcs={s:read('../bank/'+s+'/memory.json') for s in pool['items']}

import csv,sys
from collections import Counter
assert plan['id']=='036bf6fe566f69ef80c3bd8eb50a98d996d64d7c5af1a21c23945ab965fb462b'
assert sha(P('../bank/frozen.json').read_bytes())=='e93dc1422270996e3edaba66f93aba524b2f375b68b6cd74c717b45cb38c7d49'
assert len(srcs)==6 and len(pts)==20
repo=lambda t:t.split(':')[-1].rsplit('-',1)[0]
assert not set(map(repo,srcs)).intersection(repo(x['task'])for x in pts.values())
d=read('retrieval/tasks.json')
goals={x['task']:x['goal']for x in d}
mem={}
for s,x in srcs.items():
 assert sha(serial(x))==pool['items'][s] and x['task']==s
 tr=next(p for p in sorted((P('../runs/source')/s).glob('attempt-*'))if(p/'solved.json').exists())
 src=read(tr/'transcript.json'); assert sha(serial(src))==x['trace_sha']
 txt='\n\n'.join(x['items'])
 mem[s]=sha(txt.encode())
 print('source',s,len(x['items']),len(txt),len(src),[h for h in ['stage','/opt/miniconda3/pkgs','FAIL_TO_PASS','PASS_TO_PASS','model.patch','gold.patch','test.patch','/tests/test.patch']if h in txt],['cache' if '/opt/miniconda3/pkgs' in serial(src).decode()else 'clean'],file=sys.stderr)
 assert not any(q['task'] in txt or q['instruction'].strip()in txt for q in pts.values())
r=read('retrieval/metadata.json')
proof=read('verified.json'); rows=[];c=Counter()
for k,n,a in plan['jobs']:
 q=pts[k];task=q['task']
 src=plan['memory'][task]['source']
 assert goals[task]==q['instruction']and src==r['rankings'][task][0]['source']
 assert plan['memory'][task]['sha']==mem[src]
 m=mem[src] if a=='rb' else None
 paths=sorted((P('runs')/k/str(n)/a).glob('attempt-*'))
 for f in paths:
  i=read(f/'audit/device/identity.json');ini=read(f/'audit/device/initial-input.json')
  g=read(f/'official.json')if(f/'official.json').exists()else {}
  assert i['memory']==m and i['observations']==proof['observations'][k] and i['goal']==sha(q['instruction'].encode())and i['prefix']==sha(serial(q['records']))
  assert ini['memory']==int(a=='rb')and ini['transcript']==1 and ini['goal']
  assert i['worker']==sha(P('worker.mjs').read_bytes()) and i['conditions']==sha(P('conditions.mjs').read_bytes())
  row=dict(task=task,n=n,arm=a,attempt=f.name,is_last=int(f==paths[-1]),score=g.get('score',''),source=src if m else '',memory_count=ini['memory'],memory_hash=m,observations=i['observations'])
  rows.append(row);c[a,'tries']+=1;c[a,'passes']+=g.get('score',0)
  if m and g.get('score'):c[src,'passes']+=1
print('total',len(rows),c,file=sys.stderr)
out=csv.DictWriter(sys.stdout,fieldnames=list(rows[0]),lineterminator='\n');out.writeheader();out.writerows(rows)
