"""SWE-Verified, ten nested replicates per arm, original solver and cumulative budget."""
import fcntl, math, os, random, sys, threading
from pathlib import Path
from wire import ROOT, read, save, now, sha, serial, log
from roll_resume_v2 import F, REV, PATCH, PLAN, api, runner, queue, stream, accounting, formal
from strict_points import B, OLD, require, validate, prefix_rows
from strict_report import validate_design

REPEATS=10
# Source suffix, inclusive decision, evidence type. No downstream branch reward enters this list.
CORE=[(7324,20),(4687,30),(7080,57)]
PROBES=[(6599,21),(7229,31)]
def prior():
    old=read(OLD/'design.json')
    require(old['id']==PLAN==sha(serial({k:v for k,v in old.items() if k!='id'})),'old plan drift')
    require(read(OLD/'offline.json')['verified']==PLAN and read(OLD/'DRAIN')['plan']==PLAN,'old guard drift')
    stop=read(B/'exclude-old.json')
    state=read(OLD/'state.json')
    require(stop['plan']==state['plan']==PLAN and stop['release']==REV and stop['new']==B.name and
            state['phase']=='paused' and not state['active'] and not Path('/proc',str(state['pid'])).exists(),'not drained')
    require(not any((p/n).exists() for p in (OLD,formal.PILOT) for n in ('STOP','USER-STOP','PAID_START_HOLD')),'stopped')
    hold=read(OLD/'HOLD')
    require(hold==stop or (hold['reason']=='six engineering failures' and hold['at']>=stop['at']),'unrelated old hold')
    for pid,rep,arm in stop['jobs']:
        last=sorted((OLD/'runs'/pid/str(rep)/arm).glob('attempt-*'))[-1]
        require((last/'official.json').exists() or (read(last/'failed.json')['error']=='held'
                and read(last/'failed.json')['at']>=stop['at']),'unrelated interruption')
    probe=read(F/'probe-ok.json')
    require(probe['release']==REV==stop['release'] and probe['sources']==PATCH,'transport drift')
    require(old['cfg']==api.CFG and old['transport']==sha(api.DEEP.read_bytes()) and
            all(sha((ROOT/k).read_bytes())==v for k,v in old['sources'].items()),'solver drift')
    require(old['batch_ceiling_cny']+old['pilot_accounted_cny']<=100,'cap drift')
    return old

def identify():
    main=read(B/'prepared.json')
    listing=read(B/'listing.json')
    last=read(B/'later.json')
    for o,k in [(main,'strict_points.py'),(listing,'strict_listing.py')]:
        require(o['script']==sha((ROOT/k).read_bytes()),'preparation script drift')
    choices=main['points']+[listing['point']]
    if last['ok']:choices.append(last['point'])
    by_cut={(int(p['task'].rsplit('-',1)[1]),p['cut']):p for p in choices}
    groups=[]
    for batch in (CORE,PROBES):
        batch_points=[]
        for key in batch:
            if key not in by_cut and key==(7229,31):continue
            p=validate(by_cut[key])
            require(p['id']==p['prefix_sha256'][:16] and p['cut']==p['evidence'][-1],'bad boundary')
            receipt=read(B/'points'/p['id']/'prefix.json')
            require(all(i in [r['index'] for r in receipt['prefix']] for i in p['evidence']),'unsupported evidence')
            require(p['origin']['turns']>p['cut']+1,'no actual continuation')
            if batch==CORE:
                require(p['kind']=='regression' and p['patch']!=sha(b''),'no failed edit')
            else:require(p['kind']=='repeated_failure' and len(p['evidence'])>=3,'not repeated')
            batch_points.append(p)
        groups.append(batch_points)
    return groups

def schedule(groups,rng_seed):
    orders=[]
    for group in groups:
        for rep in range(REPEATS):
            pts=list(group)
            random.Random(rng_seed+rep).shuffle(pts)
            for p in pts:
                arms=list(runner.ARMS)
                random.Random(rng_seed+int(p['id'],16)).shuffle(arms)
                offset=rep%3
                orders.extend([[p['id'],rep,a] for a in arms[offset:]+arms[:offset]])
    return orders

def build():
    old=prior()
    base,mem=runner.prepare()
    require(base['id']==old['pilot'] and base['memory']==old['memory'],'memory changed')
    groups=identify()
    pts=sum(groups,[])
    require(len(set(p['task'] for p in pts))==len(pts),'one breakpoint per task')
    require(not set(p['id'] for p in pts).intersection(p['id'] for p in old['points']),'overlap with old points')
    jobs=schedule(groups,old['rng'])
    used=math.ceil(max(accounting(),read(OLD/'state.json')['accounted_bound_cny'])*1e8)/1e8
    left=math.floor((old['batch_ceiling_cny']-used)*1e8)/1e8
    require(0<left and left+used+old['pilot_accounted_cny']<=100.,'cumulative cap')
    sources={**old['sources'],**PATCH}
    for k in ['strict_points.py','strict_roll.py','strict_listing.py','strict_report.py']:
        sources[k]=sha((ROOT/k).read_bytes())
    plan={k:v for k,v in old.items() if k!='id'}
    plan.update(experiment=B.name,points=pts,repeats=REPEATS,jobs=jobs,previous=PLAN,
                inherited=[],sources=sources,transport_release=REV,
                previous_accounted_cny=used,batch_ceiling_cny=left,
                selection={k:sha((B/k).read_bytes()) for k in ('prepared.json','source-audit.json','listing.json','later.json','exclude-old.json')},
                cohorts=dict(failed_change=[p['id'] for p in groups[0]],repeated_symptom=[p['id'] for p in groups[1]]),
                eligibility='Same submitted failed source and verified failing checkpoint. Require task-specific unsuccessful edits or three recurrences. No branch outcome used. Distinct tasks only.',
                ordering='Interleave all three failed-change points for ten rounds first, then repeated diagnostic failures. Rotate arms in every matched triplet. Stop at original cumulative ceiling.',
                primary='Blind early semantic direction and new diagnostic evidence. Equal weight per task, nested repetitions. Report cohorts separately. No imputation for missing labels or scores.')
    plan['id']=sha(serial(plan))
    validate_design(plan)
    runner.B=api.B=api.deep.H=B
    runner.TOTAL=left
    runner.REPEATS=REPEATS
    require(not api.held() and not (B/'DRAIN').exists(),'held')
    print('design',plan['id'],len(pts),len(jobs),'ceiling',left,flush=True)
    return plan,mem

def main():
    os.umask(0o077)
    mode,=sys.argv[1:]
    require(mode in ('--test','--run'),'use --test or --run')
    locks=[]
    for path in [B/'campaign.lock',OLD/'campaign.lock',B/'prepare.lock',B/'listing.lock']:
        lock=path.open('a')
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        locks.append(lock)
    plan,mem=build()
    if (B/'design.json').exists():require(read(B/'design.json')==plan,'plan changed')
    counts=queue.precheck(runner,plan,REV)
    require(not counts['exhausted'],'review exhausted attempts')
    if mode=='--test':
        require(not (B/'runs').exists(),'already started')
        runner.test(plan,mem)
        save(B/'design.json',plan)
        save(B/'manifest.json',dict(at=now(),plan=plan['id'],repeats=REPEATS,arms=plan['arms'],jobs=len(plan['jobs']),
              budget_cny=plan['batch_ceiling_cny'],cohorts=plan['cohorts'],previous=PLAN,points=[
              {k:p[k] for k in ('id','task','cut','tools','reason','evidence','kind','source','pre_score','pre_tests','origin',
                                'history_hash','prefix_sha256','image','patch','receipts')} for p in plan['points']]))
        return
    require(read(B/'design.json')==plan and read(B/'offline.json')['verified']==plan['id'],'missing offline seal')
    api.deep.call=stream.transport(api,REV)
    runner.launch=queue.create_launch(runner,plan['id'],REV)
    held=api.held
    api.held=lambda: held() or (threading.current_thread() is threading.main_thread() and (B/'DRAIN').exists())
    log(B/'launch.jsonl',dict(plan=plan['id'],at=now(),pid=os.getpid(),counts=counts,release=REV))
    runner.supervise(plan,mem)
if __name__=='__main__':main()
