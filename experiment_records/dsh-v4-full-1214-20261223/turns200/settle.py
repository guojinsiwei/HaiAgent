"""Grade only verified cutoff artifacts from the original live controller."""
from collections import Counter
from datetime import datetime
from pathlib import Path
import fcntl,sys,os,time,traceback
from guard import D,B,PID,PLAN,ROLES,alive,now,read
sys.path.insert(0,str(B))
from wire import save,sha,serial
from roll_run import grade_one
from roll_seal import ITEMS
import host, fork_gate

def verify(d,plan):
    stop=read(d/'turns200-stop.json')
    old=read(d/'interruption.json')
    m=read(d/'meter.json')
    r=read(d/'started.json')
    j=read(d/'job.json')
    audit=d/'audit'
    device=audit/'device'
    ident=read(device/'identity.json')
    check=read(device/'initial-input.json')
    pt=next(t for t in plan['points'] if t['id']==r['point'])
    task=pt['task']
    key=[pt['id'],r['repeat'],r['arm']]
    assert d==B/'runs'/key[0]/str(key[1])/key[2]/d.name
    assert key in plan['jobs'] and old['job']==key and old['stage']=='solve' and not old['retry']
    assert old['error']=='DSH exit 1' and not old['hold']
    assert stop['target']==200 and stop['original_pid']==PID and stop['reason']=='solver_turns'
    assert stop['sandbox']==read(d/'ready.json')['sandbox']
    assert PLAN==r['plan']==plan['id']==j['experiment']==ident['experiment']==stop['plan']
    assert j['phase']=='formal' and j['cfg']==plan['cfg'] and r['task']==ident['task']==task
    assert not r['offline'] and not m['failed'] and not m['limit'] and not m['offline']
    assert 200<=m['solver']==stop['turns']<=m['physical']<=400
    assert not (audit/'provider-stop.json').exists() and not (audit/'limit.json').exists()
    assert ident['point']==key[0] and ident['arm']==key[2]==j['arm'] and j['repeat']==key[1]
    assert ident.get('source')==(plan['v4'] if key[2]=='delta_v4' else None)
    assert ident['prefix']==pt['prefix_hash'] and ident['dsh']==plan['dsh']
    assert ident['worker']==sha((B/'worker.mjs').read_bytes()) and ident['conditions']==sha((B/'conditions.mjs').read_bytes())
    assert ident['memory']==(plan['memory'][task]['sha'] if key[2]=='rb' else None)
    assert ident['goal']==sha(ITEMS[task]['goal'].encode()) and ident['samples']==1
    assert ident['solverTemperature']==plan['temperature'][key[2]] and ident['profile']['costPolicy'] is None
    assert check['transcript']==1 and check['goal'] and check['memory']==int(key[2]=='rb')
    proof=read(B/'offline-check.json')
    assert proof['verified']==PLAN and not proof['paid']
    assert ident['observations']==next(t['observations'] for t in proof['checks'] if t['point']==key[0])
    events=host.lines(audit/'dsh.jsonl')
    assert events[-1]['type']=='final' and any((x.get('reason') or {}).get('error',{}).get('code')=='TRANSPORT' for x in events[-3:])
    tools=len(host.lines(device/'tools.jsonl'))
    assert tools<=600
    rows=host.lines(audit/'host-ledger.jsonl')
    requests=[x for x in rows if x['event']=='request']
    roles=Counter(x['role'] for x in requests)
    assert sum(roles[k] for k in ROLES)==m['solver'] and len(requests)==m['logical']
    assert {x['logical'] for x in requests}=={x['logical'] for x in rows if x['event']=='ok'}
    calls=host.lines(d/'physical.jsonl')
    ids={x['uid'] for x in calls if x['event']=='start'}
    assert len(ids)==m['physical'] and ids=={x['uid'] for x in calls if x['event'] in ('ok','error')}
    assert all(x['plan']==PLAN and x['trial']==j['id'] and x['requested']==plan['cfg']['model'] for x in calls)
    assert all(x['returned']==x['requested'] for x in calls if x['event']=='ok')
    patch=(d/'workspace.diff').read_bytes()
    elapsed=(d/'workspace.diff').stat().st_mtime-datetime.fromisoformat(read(audit/'solver-start.json')['at']).timestamp()
    assert elapsed>0
    return dict(r,status='LimitsExceeded',limit='solver_turns',turns=m['solver'],exit=1,tools=tools,roles=roles,
        observations=ident['observations'],patch_sha=sha(patch),patch_bytes=len(patch),changed=sha(patch)!=pt['patch'],
        seconds=elapsed,finished=old['at'],cost_estimate=m['spent'],turn_cap=200,cutover_overrun=m['solver']-200,
        cutover_record=stop,elapsed_source='workspace.diff mtime minus solver-start',original_exit=old['error'])
def pending():
    for f in sorted((B/'runs').glob('*/*/*/attempt-*/turns200-stop.json')):
        d=f.parent
        if (d/'interruption.json').exists() and not any((d/n).exists() for n in ('official.json','solved.json','assessment-error.json','turns200-review.json')):
            yield d
def handle(plan,check=False):
    for d in list(pending()):
        try:
            r=verify(d,plan)
            print('verified',d.relative_to(B),r['turns'],r['patch_bytes'],flush=True)
            if check:continue
            assert not (d/'grades').exists() and not (d/'grade-error.json').exists()
            save(d/'turns200-verified.json',r)
            s=grade_one(d,r)
            assert s in (0,1) and read(d/'official.json')['patch_sha256']==r['patch_sha']
            save(d/'solved.json',r)
            print('graded',d.relative_to(B),s,flush=True)
        except Exception:
            traceback.print_exc()
            if check:raise
            if not (d/'official.json').exists():
                save(d/'turns200-review.json',dict(at=now(),error=traceback.format_exc()[-650:]))
if __name__=='__main__':
    assert __debug__
    os.umask(0o077)
    plan=read(B/'design.json')
    assert plan['id']==PLAN and sha(serial({k:v for k,v in plan.items() if k!='id'}))==PLAN
    lock=(D/'grading.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if sys.argv[1:]==['--check']:handle(plan,True)
    else:
        assert sys.argv[1:]==['--watch']
        while alive():
            if not fork_gate.held():handle(plan)
            time.sleep(3)
        if not fork_gate.held():handle(plan)
