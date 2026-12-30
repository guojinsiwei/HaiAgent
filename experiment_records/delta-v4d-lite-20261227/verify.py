"""Local-only verification of the Lite offline replay and historical provenance."""
from usage import D,rows,usage,count
from collections import Counter
import hashlib,json,statistics
p=D.parents[1]/'Delta_v4D_Lite'
report=json.loads((D/'replay-result.json').read_bytes())
assert hashlib.sha256((p/'src/panel-updates.mjs').read_bytes()).hexdigest()==report['panel_sha256']
result=report['rows']
original=[r for r in rows if r['arm']=='delta_v4d']
assert len(result)==len(original)==len({r['session'] for r in result})==101
models={tuple(v[:6]) for row in original for v in row['versions']}
assert models=={('https://api.deepseek.com/v1/chat/completions','deepseek-flash','deepseek-flash',None,None,'73542ed2c8053d571c85d712aa4ac397')}
for row,r in zip(original,result):
    ledger=usage[row['folder']]
    solver=ledger['solver']
    assert (r['grade_sha'],r['bench'],r['score'])==(row['grade_sha'],row['bench'],row['score'])
    assert r['original']==sum(z['total'] for z in ledger.values())
    assert r['requests']==r['checked']==solver['calls']-solver['errors']
    assert r['officialCalls']==solver['calls'] and r['input']<=r['officialPrompt']==solver['hit']+solver['miss']
    assert r['lost']==r['extra']==0 and r['maxActive']<=2
    assert r['net']==r['old']-r['new']==r['original']-r['estimate']
    assert 0<=r['old']<=r['input']
    r['point']=row['point']
out=dict(version='delta-v4d-lite-rc1',model=list(next(iter(models))),tokenizer=report['tokenizer'],
         baseline_by_role=count(original)[0],groups={})
for name in ['all','pass','fail','SWE','TB2.1','AppWorld']:
    group=[r for r in result if name in ['all',r['bench'],'pass' if r['score'] else 'fail']]
    metrics={k:sum(x[k] for x in group) for k in ['score','original','estimate','net','old','new','officialPrompt','input','officialCalls','requests','checked','folds','rawEvidence','compactions']}
    ratios=[x['net']/x['original'] for x in group]
    metrics.update(rollouts=len(group),breakpoints=len({r['point'] for r in group}),
                   reduced=sum(x>0 for x in ratios),fraction=metrics['net']/metrics['original'],
                   panel_fraction=metrics['net']/metrics['old'],median=statistics.median(ratios))
    out['groups'][name]=metrics
    print(name,metrics['rollouts'],metrics['original'],metrics['estimate'],f"{metrics['fraction']:.2%}")
(D/'verified.json').write_text(json.dumps(out,indent=2)+'\n')
