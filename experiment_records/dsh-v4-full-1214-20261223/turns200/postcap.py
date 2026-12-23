"""Adjudicate only a settled compaction failure after Solver action 200."""
import os, fcntl, math, sys, subprocess
from datetime import datetime
from collections import Counter
from guard import B, D, PLAN, ROLES, read, now
import recover
from wire import sha, serial, save
from roll_run import grade_one
from roll_seal import ITEMS
from host import lines
from pinned import require_mini_off

def verify(d):
    plan=recover.cap.validate()
    assert read(D/'policy.json')['turns']==200 and plan['id']==PLAN
    old=read(d/'interruption.json')
    assert old['error']=='not completed' and old['stage']=='solve' and not old['hold'] and not old['retry']
    i,n,a=key=old['job']
    assert key in plan['jobs'] and d.parent==B/'runs'/i/str(n)/a
    assert sorted(d.parent.glob('attempt-*'))[-1]==d and not d.is_symlink()
    assert not any(d.parent.glob('attempt-*/official.json')) and not any(d.parent.glob('attempt-*/solved.json'))
    assert key not in read(B/'state.json')['active'] and key not in [x['job'] for x in plan['inherited']]
    assert not any((d/k).exists() for k in ('grades','assessment-error.json','grade-error.json','audit/limit.json'))
    sandbox=read(d/'ready.json')['sandbox']
    assert sandbox.startswith('mot-cl-solve-') and sandbox not in subprocess.check_output(['docker','ps','-a','--format','{{.Names}}'],text=True).splitlines()
    audit=d/'audit'
    device=audit/'device'
    m=read(d/'meter.json')
    r=read(d/'started.json')
    j=read(d/'job.json')
    assert j==recover.job(plan,key,'formal',int(d.name.split('-')[-1]))
    ident=read(device/'identity.json')
    pt=next(p for p in plan['points'] if p['id']==i)
    assert r['plan']==ident['experiment']==PLAN and not r['offline'] and r['task']==pt['task']==ident['task']
    assert r['point']==ident['point']==i and r['repeat']==n and r['arm']==ident['arm']==a
    assert ident.get('source')==(plan['v4'] if a=='delta_v4' else None)
    assert ident['prefix']==pt['prefix_hash'] and ident['dsh']==plan['dsh'] and ident['samples']==1
    assert ident['worker']==sha((B/'worker.mjs').read_bytes()) and ident['conditions']==sha((B/'conditions.mjs').read_bytes())
    assert ident['memory']==(plan['memory'][pt['task']]['sha'] if a=='rb' else None)
    assert ident['goal']==sha(ITEMS[pt['task']]['goal'].encode()) and ident['solverTemperature']==plan['temperature'][a]
    check=read(device/'initial-input.json')
    assert check['goal'] and check['transcript']==1 and check['memory']==int(a=='rb')
    proof=read(B/'offline-check.json')
    assert proof['verified']==PLAN and not proof['paid']
    assert ident['observations']==next(t['observations'] for t in proof['checks'] if t['point']==i)
    assert m['failed'] and m['error']==read(audit/'provider-stop.json')['reason']=='not completed'
    assert m['solver']==200 and not m['limit'] and not m['offline'] and 200<=m['physical']<=400
    phys=lines(d/'physical.jsonl')
    term=[x for x in phys if x['event']!='start']
    last=term[-1]
    assert all(x['plan']==PLAN and x['trial']==j['id'] and x['requested']==plan['cfg']['model'] for x in phys)
    assert len(term)==len({x['uid'] for x in term})==m['physical']
    assert {x['uid'] for x in phys if x['event']=='start'}=={x['uid'] for x in term}
    assert all(x['returned']==x['requested'] and x['http']==200 and x['usage'] and not x.get('unknown') for x in term)
    assert abs(math.fsum(x['charge'] for x in term)-m['spent'])<1e-7 and sum(x['tokens'] for x in term)==m['tokens']
    assert [x['step'] for x in term if x['role'] in ROLES and x['event']=='ok']==list(range(200))
    assert all(x['event']=='ok' for x in term[:-1]) and last['event']=='error'
    assert last['step']==200 and last['role']=='compaction' and last['error']=='not completed'
    assert last['usage']['completion_tokens']==last['max_tokens']==16384
    ledger=lines(audit/'host-ledger.jsonl')
    req=[x for x in ledger if x['event']=='request']
    assert len(req)==m['logical'] and ledger[-1]['uid']==last['uid']
    assert [x['uid'] for x in ledger if x['event']=='ok']==[x['uid'] for x in term[:-1]]
    ev=lines(audit/'dsh.jsonl')
    laststep=max(idx for idx,x in enumerate(ev) if x.get('phase')=='step_end' and x.get('step')==200)
    assert all(x['type'] not in ('tool_call','tool_result') for x in ev[laststep+1:])
    assert ev[-1]['type']=='final' and ev[-2]['reason']['error']['code']=='TRANSPORT'
    assert {x['callId'] for x in ev if x['type']=='tool_call'}=={x['callId'] for x in ev if x['type']=='tool_result'}
    tools=lines(device/'tools.jsonl')
    assert len(tools)<=600 and tools[-1]['time']/1000 <= datetime.fromisoformat(last['started']).timestamp()
    elapsed=(d/'workspace.diff').stat().st_mtime-datetime.fromisoformat(read(audit/'solver-start.json')['at']).timestamp()
    assert 0<elapsed<7200
    patch=(d/'workspace.diff').read_bytes()
    return dict(r,status='LimitsExceeded',limit='solver_turns',turns=200,tools=len(tools),roles=Counter(x['role'] for x in req),
        observations=ident['observations'],patch_sha=sha(patch),patch_bytes=len(patch),changed=sha(patch)!=pt['patch'],
        seconds=elapsed,elapsed_source='workspace.diff mtime minus solver-start',finished=old['at'],cost_estimate=m['spent'],
        exit=None,post_limit_error=old['error'],post_limit_uid=last['uid'],verified_at=now(),recovery='post-cap compaction; original patch')
if __name__=='__main__':
    assert __debug__
    os.umask(0o077)
    lock=(D/'grading.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    require_mini_off()
    assert not recover.g.held()
    d=(B/sys.argv[2]).resolve()
    assert d.is_relative_to(B/'runs')
    record=verify(d)
    print('verified',d,record['turns'],record['patch_bytes'],record['patch_sha'],flush=True)
    if sys.argv[1]=='--grade':
        assert not recover.g.held() and not (d/'official.json').exists()
        save(d/'post-cap-verified.json',record)
        s=grade_one(d,record)
        assert s in (0,1) and read(d/'official.json')['patch_sha256']==record['patch_sha']
        save(d/'solved.json',record)
        print('official',s,flush=True)
