import json,collections
from pathlib import Path
rows=[json.loads(s) for s in Path('projects/baseline-token-rows.jsonl').read_text(encoding='utf-8-sig').splitlines() if s]
groups=collections.defaultdict(list)
for x in rows:groups[(x['method'],x.get('candidate','fixed'))].append(x)
def stat(rs):
 n=len(rs);s=sum(x['score']==1 for x in rs);i=sum(x['input'] for x in rs);o=sum(x['output'] for x in rs)
 return {'n':n,'success':s,'rate':s/n if n else None,'mean_tokens':(i+o)/n if n else None,'tokens_per_success':(i+o)/s if s else None,'input':i,'output':o,'calls_mean':sum(x['calls'] for x in rs)/n if n else None}
for k,v in groups.items():print('ALL',k,stat(v))
z={x['task']:x for x in rows if x['method']=='ZHB'}
for k,v in groups.items():
 if k[0]=='ZHB':continue
 v=[x for x in v if x.get('repeat',0)==0];m={x['task']:x for x in v};common=set(z)&set(m)
 print('PAIRED',k,'ZHB',stat([z[t] for t in common]),'BASE',stat([m[t] for t in common]));print('MISSING',k,sorted(set(z)-set(m)))
maps={k:{x['task']:x for x in v if x.get('repeat',0)==0} for k,v in groups.items()}
if maps:
 common=set.intersection(*(set(x) for x in maps.values()));print('COMMON_ALL',len(common))
 for k,m in maps.items():print('COMMON',k,stat([m[t] for t in common]))
