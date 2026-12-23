"""Read only whitelisted model identifiers, endpoint metadata and field names."""
import json,re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from verify import ROOT
import verify
records=list(map(json.loads,(ROOT/'pairs.jsonl').read_text(encoding='utf8').splitlines()))
verify.program=verify.program.split('records=[]')[0]+r"""
out=[]
for z in TRIALS:
 l=Path(z)
 if B not in l.parents: continue
 d={}
 for fn in ['provider-events','route','relay-wire','gpt-settlement']:
  p=l/(fn+'.jsonl')
  if not p.is_file():continue
  fields=set()
  cnt=Counter()
  for e in events(p):
   if not isinstance(e,dict):continue
   fields.update(e)
   typ=e.get('event',e.get('type',None))
   if typ and not re.fullmatch('[a-zA-Z_0-9-]{1,40}',str(typ)):typ='other'
   cnt['events',typ]+=1
   for k,v in e.items():
    if isinstance(v,str) and re.search(r'(?i)model|version|snapshot|fingerprint|endpoint|^url$',k):
     if not re.match(r'^(?:https://(?:api|api-cn)\.relaycore\.cn/v1/[a-z/]+|(?:deepseek|gpt-)[a-zA-Z0-9.\-]{0,64})$',v):continue
     cnt[typ,k,v]+=1
  d[fn]=dict(fields=sorted(fields),counts=[[*k,n] for k,n in cnt.items()])
 out.append(dict(source=z,data=d))
print(json.dumps(out))
"""
verify.pilot=[{'trial':r['source']} for r in records if r['server']=='surf3']
wz=[r['source'] for r in records if r['server']=='wz7']
verify.program=verify.program.replace('for z in TRIALS:', 'for z in (TRIALS if str(B).startswith("/mnt/") else '+repr(wz)+'):')
if __name__=='__main__':
 with ThreadPoolExecutor(max_workers=2) as pool:obs=sum(pool.map(verify.fetch,['surf3','wz7']),[])
 assert len(obs)==len(records)
 (ROOT/'identities.json').write_text(json.dumps(obs,ensure_ascii=False,indent=1),encoding='utf8')
 cnt=Counter()
 for r in obs:
  for k,v in r['data'].items():
   for c in v['counts']:
    if len(c)==4:cnt[k,*c[:-1]]+=c[-1]
 print(cnt)

