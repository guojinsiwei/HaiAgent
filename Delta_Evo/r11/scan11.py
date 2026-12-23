"""Training-only journal census. No user, command, answer or grader text in model data."""
from collections import Counter
from pathlib import Path
import hashlib
import os
from engine import ROOT, read, digest, save, check

BASE=ROOT.parent
PREV=BASE/'delta-evo-r10-20261217'
TASKS=['swegym:bokeh__bokeh-13641','appworld:d0b1f43_2',
       'swegym:getmoto__moto-5893','appworld:229360a_3',
       'swegym:bokeh__bokeh-13422','appworld:34d9492_3',
       'swegym:getmoto__moto-5177','appworld:07b42fd_3']

def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def enumerate_jobs():
    for s in sorted(BASE.glob('delta2-evo-pilot-20261214*')):
        study=s/'study'
        for d in sorted((study/'attempts').glob('*')):
            jobs=sorted(d.glob('*/job.json'))
            if not jobs:continue
            j=read(jobs[0])
            check(all(read(q)==j for q in jobs),'pilot identity')
            yield s,j,study/'results'/d.name,True
    for s in sorted([*BASE.glob('delta-r*-2026121[56]*'),PREV]):
        for pat in ['runs/*/*/job.json','runs/*/*/*/job.json','recovery/*/*/job.json',
                    'continuing/*/*/job.json','repairs/*/*/job.json','validation-retry1/runs/*/*/job.json']:
            for f in sorted(s.glob(pat)):
                if f.parent.name not in ('parent','child'):continue
                yield s,read(f),f.parent/'audit',False
    s=BASE/'delta-r81-complete-20261216'
    g=read(s/'mypy-grade/verified.json')
    d=BASE/'delta-r8-retry1-20261216/runs'/g['job']/'child'
    a=s/'mypy-grade'/g['folder']/'audit'
    check(g['added_requests']==0 and sha(a/'official.json')==g['official_sha256'] and
          read(d/'job.json')['experiment']==g['experiment'],'corrupt regrade')
    yield s,read(d/'job.json'),a,False

def inventory():
    byid={x['id']:x for x in read('all.json')['tasks']}
    old={c['row']['id'] for c in read(PREV/'validation-cases.json')}
    held={byid[k]['group'] for k in TASKS}
    check(not old.intersection(TASKS) and len(set(TASKS))==8 and
          all(byid[k]['split']=='validation' for k in TASKS),'split')
    out=[];counts=Counter();seen={};hashes=set();aliases=[];canonical=set()
    for s,j,a,pilot in enumerate_jobs():
        if j.get('split')!='train':
            counts['outside_train']+=1
            continue
        t=j['task']; meta=byid[t]
        check(meta['split']=='train' and meta['group']==j['group'] and
              meta['group'] not in held and t not in TASKS,'training leak')
        check(a.is_relative_to(s),'unexpected source')
        if a!=a.resolve():
            aliases.append((a.resolve(strict=True),digest(j)))
            counts['alias']+=1
            continue
        canonical.add((a,digest(j)))
        if not (a/'official.json').is_file():
            counts['missing_grade']+=1
            continue
        grade=read(a/'official.json')
        check(grade['id']==t and grade['score'] in (0,1),'official mismatch')
        if pilot:
            r=read(a/'run.json')
            check(r['id']==j['id']==a.name and r['engineeringClean'],'pilot')
        else:
            pin=read(a/'pair-identity.json'); wire=read(a/'pair-transport.json')
            check(all(pin[k]==j[k] for k in ('task','experiment','arm','source','policyId'))
                  and all(wire[k]==j[k] for k in ('experiment','task','arm')),'transport ID')
            check(wire['ok'] and not wire['unsettled'] and not (a/'provider-stop.json').exists(),'meter')
        if j['arm']=='child' and not pilot:
            check(read(a/'prefix-proof.json')['verified'],'unverified fork')
        paths=list((a/'kz').glob('*.jsonl'))
        check(len(paths)==1 and paths[0].resolve()==paths[0],'journal mismatch')
        f=paths[0]; h=sha(f)
        if j['id'] in seen or h in hashes:
            check(seen.get(j['id'])==(h,t,grade['score']),'inconsistent copy')
            counts['duplicate']+=1
            continue
        seen[j['id']]=(h,t,grade['score']);hashes.add(h)
        out.append(dict(dataset=s.name,path=str(f.relative_to(BASE)),sha=h,job=j['id'],
                        task=t,group=meta['group'],domain=meta['benchmark'],arm=j['arm'],
                        source=j['source'],policy=j['policyId'],score=int(grade['score'])))
    check(all(row in canonical for row in aliases),'unindexed alias')
    counts.update(scored=len(out),tasks=len({r['task'] for r in out}),
                  groups=len({r['group'] for r in out}),passed=sum(r['score'] for r in out))
    return dict(stats=dict(counts),holdout=TASKS,rows=out)

def scan():
    from trajectory_features11 import summarize_trace
    data=read('inventory11.json')
    rows=[]
    for i,r in enumerate(data['rows']):
        f=BASE/r['path']
        check(sha(f)==r['sha'],'journal changed')
        summary=summarize_trace(f)
        rows.append(dict(job=r['job'],summary=summary))
        if (i+1)%100==0: print('FEATURES',i+1,flush=True)
    check(len(rows)==data['stats']['scored'] and len(rows)>=500,'partial census')
    stats=Counter()
    for row in rows:
        stats.update({k:v for k,v in row['summary'].items() if type(v)==int})
    print('SUMMARY',len(rows),dict(stats),Counter(r['summary'].get('prefix_state') for r in rows))
    save('features11.json',dict(inventory=digest(data),stats=dict(stats),rows=rows))

if __name__=='__main__':
    import sys
    os.umask(0o077)
    check(ROOT==Path.cwd() and ROOT.name=='delta-evo-r11-20261217' and
          not (ROOT/'campaign.json').exists() and not (ROOT/'generation').exists(),'sealed or wrong root')
    if sys.argv[1:]==['index']:
        data=inventory()
        print(data['stats'],Counter(r['domain'] for r in data['rows']),Counter(r['dataset'] for r in data['rows']))
        save('inventory11.json',data)
    elif sys.argv[1:]==['scan']:scan()
    else:raise SystemExit('index or scan')
