"""Join redacted verifier summaries to matched historical trials."""
from compare import *
import re
def save(name,rows):
    with (HERE/name).open('w',encoding='utf-8-sig',newline='') as h:
        w=csv.DictWriter(h,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def run(i):return meta[i]['source'].split('/')[-3]
def source(p):return {x['run']:x for x in map(json.loads,(HERE/p).read_bytes().splitlines())}
swe=source('swe_reports.jsonl')
tb=source('tb_reports.jsonl')
calls=load(HERE/'verification_calls.json')
comments={}
for f in ('pilot','ds','gpt61','swe'):
    for line in (HERE/(f+'.tsv')).read_text(encoding='utf-8-sig').splitlines():
        if line.strip():
            i,one,two,note=line.split('\t')
            assert i not in comments
            comments[i]=(one,two,note)
assert len(comments)==len(wins)==50 and len(swe)==110 and len(tb)==40
call_list=[]
pilot={(r['method'],r['task']):r['trial'] for r in load(SRC.parent/'semantic-audit-20261218/tb2/manifest.json')}
for p in [SRC/'swe/traces.jsonl',SRC/'tb/pairs.jsonl',SRC.parent/'semantic-audit-20261218/tb2/traces.jsonl']:
    for line in p.read_bytes().splitlines():
        a=json.loads(line)
        if a['method']!='recuris':continue
        path=a['source'] if 'source' in a else pilot[(a['method'],a['task'])]
        matches=[v for v in calls if v==path.split('/')[-3]]
        if not matches:continue
        assert len(matches)==1
        v=matches[0]
        i=next(i for i in meta if run(i)==v)
        nums={x['meter']:x for x in a['steps']}
        if 'source' not in a:
            filtered=[x for x in a['steps'] if not re.match(r'^Error: (invalid justification|sandbox escalation)',x.get('out') or '',re.I)]
            for j,x in enumerate(filtered,1):x['n']=j
        d=load(SRC/'blind'/meta[i]['group']/(i+'.json'))['steps']
        for meter in calls[v]:
            x=nums[meter]
            assert d[x['n']-1]['cmd']==x['cmd']
            call_list.append(dict(id=i,task=a['task'],meter=meter,action=x['n'],exit=x['exit']))
assert len(call_list)==sum(map(len,calls.values()))
save('verification_steps.csv',call_list)
base={'d0a606df6':29,'dcc2e39ed':28,'bb5cdd8dc':31,'bd69ca918':30,'0ab50aa0d':42,'018ae862e':85}
bad=set(); out=[]
for r in pairs:
    if r['benchmark']!='SWE-Verified':continue
    for m in ['D','B']:
        i=r[m+'_id']; x=swe[run(i)]
        assert x['official']==int(r[m+'_official'])
        error=' '.join(x['errors'])
        broken="No module named 'conda'" in error and 'pytest: command not found' in error
        assert broken==(i in base)
        if broken:
            assert i in base and x['fix_pass']==x['keep_pass']==0
            a=load(SRC/'blind/swe'/(i+'.json'))['steps'][base[i]-1]
            assert '/opt/miniconda3/bin' in a['cmd'] and str(a['exit'])=='0'
            bad.add(r['pair'])
        out.append(dict(id=i,task=r['task'],model=r['model'],method=meta[i]['method'],score=x['official'],target_pass=x['fix_pass'],target_fail=x['fix_fail'],prior_pass=x['keep_pass'],prior_fail=x['keep_fail'],base_edit_step=base.get(i,''),conda_pytest_error=int(broken),run=x['run']))
assert len(bad)==6
save('swe_all.csv',out)
rows=[]
for j,r in enumerate(wins):
    i=r['D_id'];o=r['B_id']
    one,two,note=comments[i];loser=i if r['D_official']=='0' else o
    for m,ran in [('D',one),('B',two)]:
        assert max(map(int,re.findall(r'\d+',ran)),default=0)<=len(arm(j,m)),(j,m)
    if r['benchmark']=='SWE-Verified':
        x=swe[run(loser)]
        reason='Conda import error, pytest not started' if r['pair'] in bad else ' '.join(x['target_failed'])
    elif run(loser) in tb:
        x=tb[run(loser)]
        reason=' | '.join(x['failed'][:1]+x['errors'][:2])
    else:reason='仅统计比分'
    rows.append(dict(benchmark=r['benchmark'],task=r['task'],model=r['model'],cny=r['cny'],delta=r['D_official'],recuris=r['B_official'],delta_id=i,delta_steps=one,recuris_id=o,recuris_steps=two,observation=note,official_failure=reason,failed_run=run(loser)))
save('differences.csv',rows)
def fields(name,g):
    points=Counter((x['D_official'],x['B_official']) for x in g)
    a,b=points['1','0'],points['0','1']
    return dict(sample=name,runs=len(g),unique_tasks=len(set(v['task'] for v in g)),delta=points['1','1']+a,recuris=points['1','1']+b,delta_only=a,recuris_only=b,both_pass=points['1','1'],both_fail=points['0','0'])
stats=[]
for name,sub in [('all',pairs)]+[(key,[x for x in pairs if x['benchmark']==key]) for key in ['TB2.0','SWE-Verified']]:
    stats.append(fields(name,sub))
    for k in sorted({x['model'] for x in sub}):stats.append(fields(name+' '+k,[x for x in sub if x['model']==k]))
    if name!='TB2.0':stats.append(fields(name+' excluding 6 Conda pairs',[x for x in sub if x['pair'] not in bad]))
save('summary.csv',stats)
print((HERE/'summary.csv').read_text(encoding='utf-8-sig'))
