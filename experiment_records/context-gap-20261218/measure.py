"""Tabulate two observable symptoms, not a semantic classifier."""
from audit import *

# Enumerate only terminal shell diagnostics. A quoted error printed as file contents is not a fresh error.
MISS=re.compile(r'(?m)^(?:\[stderr\]\s*)?(?:bash|(?:\./)?serve\.sh): line \d+: ([\w.-]+): command not found\b')
def missing(d):
    hist=defaultdict(list)
    for a in d:
        if re.match(r'^(?:read|grep|edit|write|glob) \{',cmd(a)):continue
        for k in sorted(set(MISS.findall(output(a)))):
            hist[k].append(a)
    return hist
def build():
    meta={r['id']:r for r in readcsv(SRC/'trials.csv') if r['group'] in ('swe','pilot','tb')}
    pairs=readcsv(SRC/'pairs.csv')
    expected={r[k] for r in pairs if r['baseline']=='recuris' for k in ['D_id','B_id']}
    assert len(expected)==380 and set(meta)==expected
    common={r[k]:min(int(meta[r[j]]['actions']) for j in ('D_id','B_id'))
            for r in pairs if r['baseline']=='recuris' for k in ('D_id','B_id')}
    flags=[]; rpt=[]; errors=[]
    for i,t,q,d in data():
        m=meta[i]
        assert m['task']==q and len(d)==int(m['actions'])
        k={z:m[z] for z in ['id','benchmark','task','model','method','cny','official']}
        hist=missing(d)
        opp=any(d[-1]['turn']>x[0]['turn'] for x in hist.values())
        for token,arr in hist.items():
            if not any(a['turn']>arr[0]['turn'] for a in arr):continue
            errors.append(dict(k,tool=token,steps=' '.join(str(a['n']) for a in arr),turns=' '.join(str(a['turn']) for a in arr)))
        ranges=[]
        for b,e,w in sorted(cycles(d)):
            first=d[b:b+w]
            category='read' if all(cmd(a).startswith('read ') for a in first) else 'test_or_inspect'
            if any('sleep ' in cmd(a) for a in first):
                category='poll'
            gap=any(y['n']!=x['n']+1 or y['turn']!=x['turn']+1 for x,y in zip(d[b:e-1],d[b+1:e]))
            incomplete=any(re.search(r'<(?:\.\.\.|…)>|truncated',output(a),re.I) for a in first)
            r=dict(k,start=d[b]['n'],end=d[e-1]['n'],width=w,cycles=(e-b)//w,
                   copies_after_first=e-b-w,category=category,turn_gap=int(gap),clipped=int(incomplete))
            rpt.append(r)
            if category!='poll':ranges.append(r)
        flags.append(dict(k,pair=m['pair'],actions=len(d),read_calls=sum(cmd(a).startswith('read ') for a in d),
                   common_length=common[i],common_cycle=int(any(not any('sleep ' in cmd(a) for a in d[b:b+w]) for b,e,w in cycles(d[:common[i]]))),
                   opportunity=int(opp),repeated_missing=int(any(a['turn']>arr[0]['turn'] for arr in hist.values() for a in arr)),
                   repeated_block=int(bool(ranges)),min5=int(any(r['cycles']>=5 for r in ranges)),
                   strict=int(any(not r['turn_gap'] and not r['clipped'] for r in ranges)),
                   after_first=sum(r['copies_after_first'] for r in ranges)))
    assert {r['id'] for r in flags}==expected and len(flags)==380
    save('screen.csv',flags);save('cycles.csv',rpt);save('missing.csv',errors)
    result=[]
    for bench in ['all','TB2.0','SWE-Verified']:
        for method in ['delta','recuris']:
            group=[r for r in flags if r['method']==method and bench in ('all',r['benchmark'])]
            out=dict(benchmark=bench,method=method,n=len(group),unique=len({r['task'] for r in group}))
            for k in ('actions','read_calls','opportunity','repeated_missing','repeated_block','min5','strict','after_first','common_length','common_cycle'):
                out[k]=sum(x[k] for x in group)
            out['cycles_tasks']=len({x['task'] for x in group if x['repeated_block']})
            out['missing_tasks']=len({x['task'] for x in group if x['repeated_missing']})
            out['passed_with_cycle']=sum(int(x['official']) for x in group if x['repeated_block'])
            result.append(out)
    save('summary.csv',result)
    print((ROOT/'summary.csv').read_text(encoding='utf-8-sig'))
    print('all cycle segments',len(rpt),'missing tokens',len(errors))
    print('missing repeats',[(x['id'],x['tool'],x['steps']) for x in errors])
if __name__=='__main__':build()
