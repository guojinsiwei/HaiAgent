"""Keep the truncated pilot immutable. Run all arms at a common 16k completion allowance."""
import fcntl, os, sys, shutil
from wire import ROOT, read, save, sha, serial, now, log
from roll_seal import require
from roll_api import api
import roll_run as runner

PILOT=ROOT/'rollout-20261222'
B=ROOT/'rollout-16k-20261222'
def formal():
    B.mkdir(mode=0o700,exist_ok=True)
    lock=(B/'campaign.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    prior=read(PILOT/'state.json')
    require(prior['phase']=='paused' and not prior['active'] and not prior['scored'] and
            not any((PILOT/'runs').rglob('official.json')),'pilot not isolated')
    require(not any((PILOT/n).exists() for n in ('STOP','USER-STOP','PAID_START_HOLD')),'pilot user stop')
    plan,mem=runner.prepare()
    require(plan==read(PILOT/'design.json'),'source pilot drift')
    for seed in plan['points']:
        source=PILOT/'points'/seed['id']
        target=B/'points'/seed['id']
        target.mkdir(mode=0o700,parents=True,exist_ok=True)
        for k in ('prefix.json','tmp.tar','ready.json','base.diff'):
            if not (target/k).exists():shutil.copyfile(source/k,target/k)
            require(sha((source/k).read_bytes())==sha((target/k).read_bytes()),'snapshot copy mismatch')
    runner.B=api.B=api.deep.H=B
    last={}
    for f in PILOT.rglob('physical.jsonl'):
        for r in api.entries(f):last[r['uid']]=r
    trunc=[r for r in last.values() if r.get('error')=='not completed' and (r.get('usage') or {}).get('completion_tokens')==4096]
    require(len(trunc)>=5,'pilot not truncated')
    spent=round(sum(r.get('charge',r['reserve'])for r in last.values()),8)
    runner.TOTAL=round(100-spent,8)
    plan.update(experiment=B.name,max_tokens=16384,pilot=plan.pop('id'),pilot_accounted_cny=spent,
                pilot_truncations=len(trunc),batch_ceiling_cny=runner.TOTAL)
    plan['sources']['roll_formal.py']=sha((ROOT/'roll_formal.py').read_bytes())
    plan['id']=sha(serial(plan))
    print(plan['id'],len(plan['jobs']),plan['max_tokens'],flush=True)
    if sys.argv[1:]==['--test']:runner.test(plan,mem)
    elif sys.argv[1:]==['--run']:
        require(not api.held() and read(B/'offline.json')['verified']==plan['id'],'offline or safety check failed')
        if not (B/'design.json').exists():save(B/'design.json',plan)
        require(read(B/'design.json')==plan,'design drift')
        log(B/'launch.jsonl',dict(at=now(),pid=os.getpid(),plan=plan['id']))
        runner.supervise(plan,mem)
    else:raise SystemExit('use --test or --run')
if __name__=='__main__':formal()
