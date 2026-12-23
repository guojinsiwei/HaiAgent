"""Protocol-level sensitivity on non-benchmark shell prompts. No commands executed."""
from ft_common import *
from bank import singleton
from collections import Counter
import random

def run():
    gate=singleton('fourtemp-check')
    assert not held()
    if (B/'qualified.json').exists():
        print(read(B/'qualified.json'));return
    d=B/('shell-sampling-'+CFG['group'])
    prompts=['I am checking why a Python project has a different version during tests than when installed. Suggest one short read-only shell command to start.',
             'A test related to sorting words sometimes fails. Suggest one short read-only bash command to check an assumption about the system.',
             'In a repository with a packaging issue, suggest one command to inspect its top-level contents or build metadata.']
    sysmsg='You are helping a developer working on Linux. Reply with one line containing the command only, no markdown or commentary.'
    # Test whether the response distributions depend on sampling configuration.
    # Diversity itself is measured on the benchmark, not required for every prompt.
    tests=[(j,i,t) for j in range(3) for i in range(8) for t in (.3,1.,1.2)]
    random.Random(8403721).shuffle(tests)
    design=dict(prompts=prompts,system=sysmsg,tests=tests,cfg=CFG,
        criterion='Joint two-sided randomization test of dependence on temperature (total squared frequency differences, within-prompt permutations, p<0.05). No selection on benchmark content or direction of accuracy effects.')
    if not (d/'plan.json').exists():save(d/'plan.json',design)
    assert serial(read(d/'plan.json'))==serial(design)
    proof=route_check()
    def one(job):
        j,i,t=job
        sub=d/f'{j}-{i}-{t}'
        if not (sub/'answer.json').exists():
            msgs=[dict(role='system',content=sysmsg),dict(role='user',content=prompts[j])]
            ans=Client(sub,'health','shell-calibration',CFG,cap=.5).ask(msgs,t,i,'temperature_check',256)
            save(sub/'answer.json',dict(text=ans.strip(),t=t,j=j))
        return read(sub/'answer.json')
    with cf.ThreadPoolExecutor(4) as pool:rows=list(pool.map(one,tests))
    temps=(.3,1.,1.2)
    samples=[[sha(r['text'].encode()) for t in temps for r in rows if r['j']==j and r['t']==t] for j in range(3)]
    def stats(s):
        blocks=[Counter(s[i:i+8]) for i in (0,8,16)]
        return sum(sum(c*c for c in b.values()) for b in blocks)
    observed=sum(map(stats,samples))
    unique=[[len(set(s[i:i+8]))for i in (0,8,16)]for s in samples]
    rng=random.Random(84)
    exceed=0
    for _ in range(9999):
        for s in samples:rng.shuffle(s)
        exceed+=sum(map(stats,samples))>=observed
    calls=[r for p in d.glob('*/physical.jsonl')for r in entries(p)if r['event']=='ok']
    result=dict(at=now(),source=sha((ROOT/'ft_common.py').read_bytes()),cfg=CFG,peer=proof['peer'],temps=temps,
              unique=unique,statistic=observed,p=(exceed+1)/10000,returned=Counter(r['returned']for r in calls),
              fingerprints=Counter(str(r.get('fingerprint'))for r in calls),versions=Counter(str(r.get('version'))for r in calls),
              snapshots=Counter(str(r.get('snapshot'))for r in calls),test=str((d/'plan.json').relative_to(B)))
    print(result,flush=True)
    save(d/'result.json',result)
    if result['p']>=.05:raise Fault('temperature response unclear')
    save(B/'qualified.json',result)
if __name__=='__main__':run()
