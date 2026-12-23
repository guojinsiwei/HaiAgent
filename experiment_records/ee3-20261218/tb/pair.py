"""Group by task digest and effective runtime configuration before using grades."""
from pathlib import Path
from collections import Counter,defaultdict
import json,gzip,hashlib
root=Path(__file__).resolve().parent
def packed(o):return json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def save(name,items):
 p=root/name
 p.with_suffix('.tmp').write_text(''.join(packed(x)+'\n' for x in items),encoding='utf-8')
 p.with_suffix('.tmp').replace(p)
rows=[];omitted=[]
for host in ('surf3','wz7','archive236'):
 data=json.loads(gzip.decompress((root/(host+'.json.gz')).read_bytes()))
 for r in data['rows']:r.update(server=host);rows.append(r)
 omitted.extend([host]+r for r in data['rejected'])
keys=defaultdict(lambda:defaultdict(list))
for r in rows:
 assert all(not rr[0] or rr[0]==r['model'] for rr in r['requested']+r['returned'])
 assert r['steps'] and r['status']=='present'
 keys[r['task'],r['checksum'],packed(r['config'])][r['method']].append(r)
def choose(arr):
 return max(arr,key=lambda r:('identity-repair' in r['batch'],r.get('started') or '',r['source']))
def short(r):return {k:v for k,v in r.items() if k not in ('steps','instruction')}
def export(name,selected):
 out=[]
 for key,pair in sorted(selected):
  for method in ('delta','recuris'):
   r=choose(pair[method])
   out.append(dict(r,pair=key))
   r['selected']=key
 save(name+'.jsonl',out)
 print(name,Counter(r['model'] for r in out if r['method']=='delta'),len(set(r['task'] for r in out)),sum(len(r['steps']) for r in out))
 return out
strict=[]
for (task,checksum,config),pair in sorted(keys.items()):
 if len(pair)!=2:continue
 a,b=(choose(pair[m]) for m in ('delta','recuris'))
 assert a['instruction']==b['instruction']
 ident='tb20-'+a['model']+'-'+hashlib.sha256(config.encode()).hexdigest()[:8]+'-'+task
 strict.append((ident,pair))
out=export('pairs',strict)
weak=defaultdict(lambda:defaultdict(list))
for r in rows:
 if r['config']['provider_group'] or r['config']['wall'] is None:
  weak[r['task'],r['checksum'],r['config']['endpoint']][r['method']].append(r)
export('mismatched', [('different-limits-'+v['delta'][0]['batch'][:30]+'-'+k[0],v) for k,v in weak.items() if len(v)==2])
save('inventory.jsonl',[short(r) for r in rows])
save('not_clean.jsonl',omitted)
