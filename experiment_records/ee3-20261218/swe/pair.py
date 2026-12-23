"""Pair by locked task image, revision, task checksum, model, endpoint, reasoning and per-job budget."""
from pathlib import Path
import gzip,json,collections
R=Path(__file__).resolve().parent
shards=[json.loads(gzip.decompress((R/name).read_bytes())) for name in ['surf.json.gz','wz.json.gz']]
allrows=[r for sh in shards for r in sh['traces']]
methods=('delta','recuris')
candidates=collections.defaultdict(dict)
for r in allrows:
    key=(r['task'],json.dumps(r['config'],sort_keys=True))
    assert r['method'] not in candidates[key]
    assert set(r['requested'])=={r['model']}
    assert r['config']['budget']['estimatePeakCny']==r['config']['per_run_cny']
    assert r['version'].startswith({'delta':'5e342ae55aae','recuris':'64b623381cde'}[r['method']])
    candidates[key][r['method']]=r
manifest=[];final=[];rest=[]
for (task,cfg),batch in sorted(candidates.items()):
    if set(batch)!=set(methods):
        for r in batch.values():rest.append({k:r[k] for k in r if k!='steps'})
        continue
    for method in methods:
        r=batch[method]
        pair='sweverified|'+r['model']+'|'+str(r['config']['per_run_cny'])+'|'+task
        m={k:r[k] for k in r if k!='steps'}
        m.update(pair=pair,benchmark='sweverified')
        manifest.append(m)
        obj={k:m[k] for k in ('pair','benchmark','task','method','model','score','source')}
        obj['steps']=r['steps']
        final.append(obj)
assert len({r['pair'] for r in final})*2==len(final)
(R/'traces.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False,separators=(',',':'))+'\n' for r in final),encoding='utf-8')
(R/'manifest.json').write_text(json.dumps(manifest,indent=1),encoding='utf-8')
(R/'exclusions.json').write_text(json.dumps(dict(no_matching_configuration=rest,other_attempts=sum((s['skipped'] for s in shards),[])),indent=1),encoding='utf-8')
print('trajectories',len(final),'actions',sum(len(v['steps']) for v in final),'distinct tasks',len({v['task'] for v in final}))
print(collections.Counter((r['method'],r['model'],r['config']['per_run_cny']) for r in manifest))
for model in ('deepseek-flash','gpt-6.1-sol'):
    print(model,[(m,sum(r['score'] for r in final if (r['method'],r['model'])==(m,model))) for m in methods])
