"""Pin identical checkpoints and exercise real worker paths without upstream access."""
import os,sys
from plan9 import *
import learn9
from preflight_g2 import signature

def paired(data):
    jobs=[]
    for i,d in enumerate(data):
        arms=[arm(d,a,'control' if a=='continue' else a) for a in RESOURCES]
        j=i%3
        jobs.extend(arms[j:]+arms[:j])
    return jobs

def tested(d,c):
    if not verified(c):return False
    p=read(ROOT/'preflight'/key(c)/'result.json')
    return (p['opening']==d['opening'] and p['features']==d['features'] and
            learn9._features(p['features']) and p['paid']==0 and p['task']==d['row']['id'])

def prepare(mode):
    check(not any(Path(f).exists() for f in ['campaign.json','armed9.json','runs']),'started')
    if mode=='demo':
        data=[]
        for p in read('bound9.json'):
            c=arm(p,'continue','control')
            if verified(c):
                r=read(ROOT/'preflight'/key(c)/'result.json')
                data.append(dict(p,opening=r['opening'],features=r['features']))
        data=order(data)[:2]
    else:
        check(mode=='all','mode')
        data=read('replayed9.json')
    check(data,'no verified points')
    jobs=paired(data)
    offline(jobs)
    ready=[];rejected=[]
    for i,d in enumerate(data):
        triad=jobs[i*3:i*3+3]
        if all(tested(d,c) for c in triad):
            ready.append(d)
        else:
            reasons=[read(ROOT/'preflight'/key(c)/'result.json').get('reason','ok') for c in triad]
            rejected.append([d['row']['id'],reasons])
    print('CHECKPOINTS',len(ready),len(rejected),rejected[:4],flush=True)
    if mode=='all':
        for s in ('train','validation'):
            xs=[p for p in ready if p['row']['split']==s]
            print(s,len(xs),Counter(x['tail']['signal'] for x in xs),Counter(tuple(x['features'].values()) for x in xs))
        save('checked9.json',dict(ready=ready,rejected=rejected,signature=signature(),paid=0))

if __name__ in ('__main__','__mp_main__'):stream81.install()
if __name__=='__main__':
    os.umask(0o077)
    prepare(sys.argv[1])
