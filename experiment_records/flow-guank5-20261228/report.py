"""Read-only, no key or network. Only fully verified outcomes count as pairs."""
from pathlib import Path
import json
from collections import Counter
B=Path(__file__).resolve().parent
def read(p):return json.loads(p.read_bytes())
plan=read(B/'design.json')
print(plan['name'],plan['id'][:12],'held=',(B/'HOLD').exists())
pairs=[]
versions=set()
errors=Counter()
allroles=Counter()
for c in plan['controls']:
    task=c['task']
    d=next((p.parent for p in (B/'runs').glob('*/job.json') if read(p)['task']==task),None)
    if not d:
        print(task,'pending')
        continue
    log=d/'physical.jsonl'
    ph=[]
    for line in (log.read_bytes().splitlines(keepends=True) if log.exists() else []):
        if line.endswith(b'\n'):ph.append(json.loads(line))
    finals=[z for z in ph if z['event']!='start']
    ok=[z for z in finals if z['event']=='ok']
    for z in finals:
        versions.add(tuple(z.get(k) for k in ('provider','group','requested','returned','version','snapshot','fingerprint'))+
                     ((z.get('route') or {}).get('peer'),))
        if z.get('error'):errors[z['error'][:95]]+=1
    tok=sum(z.get('tokens',0) for z in finals)
    roles=Counter(x['role'] for x in ok)
    allroles.update(roles)
    status='solving' if (d/'ready.json').exists() else 'restoring'
    if (d/'result.json').is_file():
        r=read(d/'result.json')
        assert r['tokens']==tok and r['score']==read(d/'audit/official.json')['score']
        status='grade='+str(r['score'])
        pairs.append((c['score'],r['score'],c['tokens'],tok))
    elif (d/'engineering.json').is_file():status='error '+read(d/'engineering.json')['error'][:120]
    elif (d/'solved.json').is_file():status='grading'
    print(task,c['temperature'],status,'responses',len(ok),'solver',roles['solver'],'tokens',tok,'unknown',sum(bool(z.get('unknown')) for z in finals))
print('roles',dict(allroles),'errors',errors.most_common(4),'versions',list(versions)[:4])
print('paired (v4 wins,Flow wins,v4 tokens,Flow tokens)',len(pairs),[sum(t) for t in zip(*pairs)])
