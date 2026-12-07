from pathlib import Path
import collections,json,sqlite3,sys,time
N=Path('/data/share/lizh639/kam-yz-engineering-rerun-20261029');O=N.parent/'kam-stability-rollout-20261029'
sys.path.insert(0,str(N));from dispatch import identity,foreign_live,read
old=read(O/'queue-state.json');groups={}
for b in ('osworld','webarena_verified'):
    rows=[]
    for k,r in old['rows'].items():
        if r['benchmark']!=b:continue
        out=O/'environments'/b/'runs/suz'/r['task'];v=read(out/'result.json')
        score=v.get('official_score')
        rows.append({'job':k,'task':r['task'],'score':score,'stage':r['stage'],'error':bool(v.get('error') or v.get('grading_error'))})
    groups[b]={'scored':sum(isinstance(r['score'],(int,float)) for r in rows),'passed':sum(isinstance(r['score'],(int,float)) and r['score']>=1 for r in rows),'rows':rows}
foreign=read(N/'foreign-workers.json');live=[{'job':r['job'],'benchmark':r['benchmark'],'disposition':r['disposition'],'live_pids':[p['pid'] for p in r['processes'] if identity(p['pid'])==p['start_ticks'] and p['start_ticks'] is not None]} for r in foreign if foreign_live(r)]
with sqlite3.connect('file:'+str(N/'accounting/budget.sqlite')+'?mode=ro',uri=True) as db:
    spend=[list(r) for r in db.execute('select status,count(*),sum(charge) from calls group by status')]
v={'time':time.time(),'old':groups,'foreign_live':live,'new':read(N/'status.json'),'gates':{p.stem:read(p) for p in (N/'gates').glob('*.json')},'accounting':spend}
(N/'history/latest-inspection.json').write_text(json.dumps(v,indent=2))
for g in groups.values():g.pop('rows')
print(json.dumps(v))
