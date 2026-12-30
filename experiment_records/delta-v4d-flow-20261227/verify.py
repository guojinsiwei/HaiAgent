"""Recompute the matched reports locally with no private request bodies."""
import csv,hashlib,json,statistics,sys,subprocess
from pathlib import Path
D=Path(__file__).resolve().parent
L=D.parent/'delta-v4d-lite-20261227'
sys.path.insert(0,str(L))
from usage import rows,count,usage,byarm
s=D.parents[1]/'Delta_v4D_Flow'/'src'
base='delta_v4d'
arms=[base,'delta_v4','rb','high','eager']
obs,matched=byarm(arms)
group=[x for x in rows if x['arm']==base]
lite=json.loads((L/'replay-result.json').read_bytes())['rows']
replay=json.loads((D/'replay-result.json').read_bytes())
assert hashlib.sha256((s/'panel-updates.mjs').read_bytes()).hexdigest()==replay['panel_sha256']
assert replay['tokenizer']=='8f9f37ca37fdc4f5fd36d5cf4d3b0e8392edb4e894fd10cc0d70b4957c8633cf'
flow={}
for x,l,r in zip(group,lite,replay['rows'],strict=True):
    key=x['point'],x['repeat']
    assert key not in flow and r['session']==l['session']
    assert x['grade_sha']==l['grade_sha']==r['grade_sha'] and r['score']==x['score']
    assert r['original']==l['original']==count([x])[1]['total']
    role=usage[x['folder']]['solver']
    assert role['calls']-role['errors']==r['requests']==r['checked']==l['checked']==r['manual']
    assert r['officialPrompt']==role['miss']+role['hit'] and 0<=r['old']<=r['input']<=r['officialPrompt']
    assert r['old']-r['new']==r['net']==r['original']-r['estimate']
    assert r['maxActive']==1 and r['lost']==0 and r['rawEvidence']==l['rawEvidence']
    flow[key]={**r,'lite':l['estimate']}
assert len(flow)==101 and len(matched)==93
for k in matched:
    assert len({(obs[a][k]['bench'],obs[a][k]['cut'],obs[a][k]['observations'],obs[a][k]['task']) for a in arms})==1
for a in arms:
    for k,x in obs[a].items():
        if a==base or k in matched:
            assert all(row[:6]==['https://api.deepseek.com/v1/chat/completions','deepseek-flash','deepseek-flash',None,None,'73542ed2c8053d571c85d712aa4ac397'] for row in x['versions'])
            assert {r[6] for r in x['versions'] if r[7]=='solver'}==({1.2} if a in [base,'delta_v4','rb'] else {1.3})
groups={'all':list(flow),'v4d_pass':[k for k in flow if flow[k]['score']],'v4d_fail':[k for k in flow if not flow[k]['score']],
        'matched':matched,'matched_non_app':[k for k in matched if flow[k]['bench']!='AppWorld'],
        'matched_all_passed':[k for k in matched if all(obs[a][k]['score'] for a in arms)]}
for bench in ['SWE','TB2.1','AppWorld']:
    groups[bench]=[k for k in flow if flow[k]['bench']==bench]
    groups['matched_'+bench]=[k for k in matched if flow[k]['bench']==bench]
for a in arms[1:]:
    groups['matched_v4d_'+a+'_passed']=[k for k in matched if obs[base][k]['score'] and obs[a][k]['score']]
out=[]
for name,keys in groups.items():
    orig=sum(flow[k]['original'] for k in keys)
    for method in ([*arms] if name.startswith('matched') else [base])+['Lite','Flow']:
        items=[obs[method if method in arms else base][k] for k in keys]
        rs,ledger=count(items)
        solver=rs['solver']
        if method in arms:
            total=ledger['total']
        else:total=sum(flow[k]['lite' if method=='Lite' else 'estimate'] for k in keys)
        cash=method in arms
        out.append(dict(sample=name,method=method,rollouts=len(keys),points=len(set(k[0] for k in keys)),
            observed_passes=sum(x['score'] for x in items) if cash else '',tokens=total,average=round(total/len(keys)),
            input_per_solver=round((solver['hit']+solver['miss']+total-ledger['total'])/solver['calls']),
            solver_calls=solver['calls'],compaction=rs['compaction']['total'],other_roles=ledger['total']-solver['total']-rs['compaction']['total'],
            basis='physical' if cash else 'fixed actions and original compactions'))
    print(name,len(keys),orig,out[-2]['tokens'],out[-1]['tokens'],f"{1-out[-1]['tokens']/orig:.2%}")
with (D/'comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=out[0].keys()); w.writeheader();w.writerows(out)
print('sessions reduced vs Lite:',sum(r['estimate']<r['lite'] for r in flow.values()))
print('checked',sum(r['checked'] for r in flow.values()))
