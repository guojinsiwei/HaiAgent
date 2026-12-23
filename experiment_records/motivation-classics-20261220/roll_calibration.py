"""Separate confirmation with the archived dispersion prompt and original high setting. No benchmark prompts."""
from collections import Counter
import random,re,fcntl
from roll_api import B,CFG,api,read,save,serial,now
def main():
    lock=(B/'preflight.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    assert not api.held()
    old=read(B/'preflight/temperatures-4096/result.json')
    assert old['success']==60
    d=B/'preflight/fixed-upper'
    prompts=[dict(role='system',content='Give ONLY the list in lower case with spaces, no explanation.'),
             dict(role='user',content='Invent eight unrelated five-letter English nouns to illustrate a vocabulary lesson. Avoid names.')]
    jobs=[(t,i)for i in range(20) for t in (.3,1.2)]
    random.Random(20261222).shuffle(jobs)
    design=dict(prompts=prompts,jobs=jobs,cfg=CFG,cap=4096,
       endpoint='Unique lower-case terms in the first eight for each setting. One-sided permutation of 40 lists, higher at T=1.2. Report previous null T=1.0 check as well.')
    if not (d/'plan.json').exists(): save(d/'plan.json',design)
    assert serial(read(d/'plan.json'))==serial(design)
    api.route_check()
    def draw(job):
        t,i=job
        p=d/f'{t}-{i}'
        if not (p/'tokens.json').exists():
            c=api.Client(p,'high' if t>1 else 'rb','dispersion',CFG,cap=1.)
            x=c.ask(prompts,t,i,'temperature_check',4096)
            save(p/'tokens.json',dict(words=re.findall('[a-z]+',x.lower())[:8],t=t))
        return read(p/'tokens.json')
    with api.cf.ThreadPoolExecutor(4) as pool:rows=list(pool.map(draw,jobs))
    n=min(len(r['words']) for r in rows)
    assert n>=6
    vals=[set(r['words'][:n])for t in (.3,1.2)for r in rows if r['t']==t]
    def stats():return [len(set.union(*vals[i:i+20])) for i in (0,20)]
    u=stats();rng=random.Random(20261222);count=1
    for _ in range(9999):
        rng.shuffle(vals)
        a,b=stats();count+=int(b-a>=u[1]-u[0])
    calls=[r for p in d.glob('*/physical.jsonl') for r in api.entries(p) if r['event']=='ok']
    summary=dict(cfg=CFG,at=now(),success=len(calls),n=n,p=count/10000,unique=u,prior_shell=old,temps=[.3,1.2],
                 observed={k:dict(Counter(str(r.get(k))for r in calls)) for k in ('requested','returned','echo','snapshot','version','fingerprint')})
    save(d/'result.json',summary)
    print(summary,flush=True)
if __name__=='__main__':main()
