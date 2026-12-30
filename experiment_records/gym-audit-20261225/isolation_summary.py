"""Recompute the leakage checks from sanitized local receipts and an older positive control."""
import gzip,json,csv,re,collections
from pathlib import Path
def jsonlines(n):return [json.loads(x) for x in open(n,encoding='utf-8-sig')]
def tab(n):return list(csv.DictReader(open(n,encoding='utf-8-sig')))
def save(n,rows):
 with open(n,'w',encoding='utf-8-sig',newline='')as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]))
  w.writeheader();w.writerows(rows)
imgs=jsonlines('isolation_images.jsonl')
assert len({x['image'] for x in imgs})==len(imgs)==20
for x in imgs:
 assert x['cache_empty'] and x['masked_tree'] and not (x['archives'] or x['candidate_files'] or x['refs'])
 assert all(path.endswith('/hypothesis/extra/pandas') for path,actual in x['dirs'])
rx=re.compile(r'/pkgs/[^/\s]+/(?:lib|Lib)/(?:python[\d.]+/)?(?:site|dist)-packages/xarray/',re.I)
old=collections.Counter()
with gzip.open('../dsh-v4-rs200-official-20261223-r2/analysis/events.jsonl.gz')as f:
 for l in f:
  x=json.loads(l)
  if any(rx.search(str(cmd)+' '+str(res)) for _,_,cmd,_,res in x.get('ev',[])):old[x['a']]+=1
assert old=={'delta_v4':1,'rb':12},old
print('prior matched',old)
mem=tab('rb_leak_attempts.csv')
assert len(mem)==358 and all(int(x['memory_count'])==int(x['arm']=='rb') for x in mem)
verified={(r['task'],r['arm'],int(r['n']),int(r['attempt'].split('-')[-1]))for r in mem if r['arm'] in ('rb','high')}
assert not {x['source'].split('-')[-1] for x in mem if x['source']}&{x['task'].split('-')[-1] for x in mem}
assert not {x['source'].rsplit('-',1)[0] for x in mem if x['source']}&{x['task'].rsplit('-',1)[0] for x in mem}
runs=jsonlines('isolation_trace.jsonl')
assert len(runs)==256
won={x['source']:x for x in tab('winner_review.csv')}
assert len(won)==37 and set(won)=={r.get('path') for r in runs if r.get('sc')==1}
rows=[]
for r in runs:
 s=r['signals']
 if r['arm']!='prefix':verified.remove((r['task'],r['arm'],r['n'],r['attempt']))
 def refs(pattern):return [e['j']for e in s if re.search(pattern,e['cmd'],re.I)]
 def steps(l):return ' '.join(map(str,l))
 assert not any('cacheSource' in e['tags'] or 'cacheSource' in e['out']for e in s)
 w=won.get(r.get('path'),{})
 rows.append(dict(task=r['task'],arm=r['arm'],repeat=r.get('n'),attempt=r.get('attempt'),score=r.get('sc'),tools=r['total'],
   conda_cache_reference=steps(refs('/opt/miniconda3/pkgs')),control_reference=steps(refs(r'/run/evo|/audit/|/opt/evo-base')),
   control_file_reference=steps(refs(r'/run/evo/(?:condition|config|policy)\.json|/audit/(?:identity|initial-input)\.json')),
   old_cache_source=0,winning_fetch_attempt=w.get('fetch_attempts',''),source=r.get('path','shared prefix')))
assert not verified
for arm in ['prefix','high','rb']:
 s=[r for r in rows if r['arm']==arm]
 print(arm,len(s),'tools',sum(r['tools']for r in s),'graded',sum(r['score']!=None for r in s),'passed',sum(r['score']==1 for r in s))
 for k in ['conda_cache_reference','control_reference','control_file_reference','winning_fetch_attempt']:
  hit=[r for r in s if r[k]]
  print(k,len(hit),collections.Counter(x['score']for x in hit))
save('isolation_coverage.csv',rows)
