"""Aggregate verified physical usage, never log task text or API credentials."""
from pathlib import Path
from collections import defaultdict,Counter
import json,gzip,hashlib,sys,subprocess,statistics
D=Path(__file__).resolve().parent
A=D.parent
cache=D/'usage.json'
sources=['rollout-metrics-20261227/features.json.gz','delta-v4d-20261227/comparison/v4d-features.json.gz','delta-v4d2-20261227/comparison/v4d2-features.json.gz']
rows=[x for f in sources for x in json.loads(gzip.decompress((A/f).read_bytes()))['rows']]
remote="""
from pathlib import Path
import json,collections,gzip,sys,hashlib
result=[]
for folder,sha in inp:
 d=Path(folder)
 assert Path.cwd() in d.resolve().parents and not d.is_absolute()
 g=(d/'official.json').read_bytes()
 if hashlib.sha256(g).hexdigest()!=sha:
  print('different grade hash',folder,sha,hashlib.sha256(g).hexdigest(),file=sys.stderr)
  result.append(None)
  continue
 m=json.loads(g)
 agg=collections.defaultdict(collections.Counter)
 for line in (d/'physical.jsonl').open('rb'):
  z=json.loads(line)
  if z['event']=='start' or not z.get('posted'):continue
  assert z['requested']==z['returned']=='deepseek-flash' and z['fingerprint']=='73542ed2c8053d571c85d712aa4ac397'
  u=z['usage']
  a,b,c=u['prompt_cache_hit_tokens'],u['prompt_cache_miss_tokens'],u['completion_tokens']
  assert a+b==u['prompt_tokens'] and a+b+c==u['total_tokens']==z['tokens']
  agg[z['role']].update(calls=1,hit=a,miss=b,out=c,total=a+b+c,charge=z['charge'],errors=int(bool(z.get('error'))))
 total=sum(v['total'] for v in agg.values())
 assert m.get('tokens',total)==total,(folder,m.get('tokens'),total)
 result.append(agg)
sys.stdout.buffer.write(gzip.compress(json.dumps(result).encode()))
"""
if '--fetch' in sys.argv:
    code='inp='+json.dumps([(x['folder'],x['grade_sha']) for x in rows])+'\n'+remote
    proc=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','StrictHostKeyChecking=yes','research-host.invalid','cd /EXAMPLE_WORKSPACE/motivation-classics-20261220 && python3 -B -'],input=code.encode(),stdout=subprocess.PIPE,check=True,timeout=160)
    aggs=json.loads(gzip.decompress(proc.stdout))
    assert len(aggs)==len(rows)
    cache.write_text(json.dumps({x['folder']:a for x,a in zip(rows,aggs) if a is not None}))
usage=json.loads(cache.read_text())
rows=[x for x in rows if x['folder'] in usage]
def byarm(group):
 out=defaultdict(dict)
 for x in rows:
  if x['arm'] in group:
   key=x['point'],x['repeat']
   assert key not in out[x['arm']]
   out[x['arm']][key]=x
 both=set.intersection(*(set(out[a]) for a in group))
 return out,both
def count(items):
 roles=defaultdict(Counter);t=Counter()
 for x in items:
  for k,v in usage[x['folder']].items():roles[k].update(v);t.update(v)
 return roles,t
def report(items):
 roles,t=count(items)
 print(len(items),sum(r['score'] for r in items),round(t['total']/1e6,3),'M',round(t['charge'],2),'CNY','hit/input',round(t['hit']/(t['miss']+t['hit']),3))
 for k,v in sorted(roles.items(),key=lambda kv:-kv[1]['total']):
  print(k,v['calls'],round(v['total']/1e6,2),'M',round(v['total']*100/t['total'],1),'%',round((v['miss']+v['hit'])/v['calls']),round(v['charge'],2))
 return t
if __name__=='__main__':
 group=['delta_v4d','delta_v4d2','delta_v4','rb','high','eager']
 o,b=byarm(group)
 for a in group:
  print(a,'matched');report([o[a][k] for k in b])
 v=list(o[group[0]].values())
 print('v4d all');report(v)
 print('v4d successes');report([x for x in v if x['score']])
 for other in ['rb','delta_v4','delta_v4d2']:
  o,b=byarm(['delta_v4d',other])
  wins=[k for k in b if all(x[k]['score'] for x in o.values())]
  for a in o:
   print(other,a,len(b),sum(o[a][k]['score'] for k in b),'common pass',len(wins),'tokens',count([o[a][k] for k in wins])[1]['total'])
