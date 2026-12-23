"""Isolated accounting, connection gate and temperature check for three-arm rollouts."""
import collections
import os
import random
from pathlib import Path
import ft_common as api
from wire import ROOT, save, read, sha, serial, now, log, Fault
B = ROOT/'rollout-20261222'
B.mkdir(mode=0o700,exist_ok=True)
api.B = api.deep.H = B
ARMS=('high','rb','delta')
CFG=api.CFG
if CFG['group']!='stable': raise RuntimeError('frozen rollout profile is stable')
def temperature(arm,step):
    if arm not in ARMS or step<0: raise ValueError('unknown branch')
    return 1.0 if arm=='high' else .3
api.temperature=temperature
api.POOL=api.threading.BoundedSemaphore(4)

def qualify():
    import fcntl
    lock=(B/'preflight.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
    assert not api.held()
    root=B/'preflight'/'temperatures-4096'
    prompts=['A Python application loads an unexpected module. Suggest a short shell command for checking module resolution.',
             'I suspect my command-line program is reading a wrong configuration. Give one short read-only shell command to start investigating.',
             'A test fails only during weekends. Suggest one short command to investigate time settings on this Linux system.']
    jobs=[(q,n,t) for q in range(len(prompts)) for n in range(10) for t in (.3,1.)]
    random.Random(1222).shuffle(jobs)
    design=dict(prompts=prompts,jobs=jobs,model=CFG,limit=4096,criteria='Two-sided permutation test of exact response frequencies within prompt. Never infer entropy from temperature alone.')
    if not (root/'design.json').exists():save(root/'design.json',design)
    assert serial(read(root/'design.json'))==serial(design)
    api.route_check()
    def test(job):
        q,n,t=job
        d=root/f'{q}-{n}-{t}'
        if (d/'output.json').exists():return
        c=api.Client(d,'high' if t==1 else 'rb','sampling',CFG,cap=.6)
        r=c.ask([dict(role='system',content='Reply with a single command only. No markdown. No explanation.'),
                 dict(role='user',content=prompts[q])],t,n,'temperature_check',4096)
        save(d/'output.json',dict(t=t,q=q,key=sha(r.strip().encode())))
    with api.cf.ThreadPoolExecutor(4) as pool:
        for i in range(0,len(jobs),8):list(pool.map(test,jobs[i:i+8]))
    series=[[read(root/f'{q}-{n}-{t}'/'output.json')['key'] for t in (.3,1.) for n in range(10)] for q in range(3)]
    def stat(s):
        return sum(sum(n*n for n in collections.Counter(x[i:i+10]).values()) for x in s for i in (0,10))
    unique=[[len(set(x[:10])),len(set(x[10:]))] for x in series]
    v=stat(series)
    rng=random.Random(1212)
    count=1
    for _ in range(9999):
        for x in series:rng.shuffle(x)
        count+=int(stat(series)>=v)
    rows=[r for p in root.glob('*/physical.jsonl') for r in api.entries(p) if r['event']=='ok']
    summary=dict(cfg=CFG,at=now(),success=len(rows),p=count/10000,unique=unique,
        known_tokens=sum(r['tokens'] for r in rows),
        observed={k:dict(collections.Counter(str(r.get(k))for r in rows)) for k in ('requested','returned','echo','snapshot','version','fingerprint')})
    print(summary)
    save(root/'result.json',summary)
    assert len(rows)==60 and summary['p']<.05, 'unclear sampling control'
    save(B/'qualified.json',summary)
if __name__=='__main__':qualify()
