"""Admit one fresh run from the frozen fork only for settled pre-limit compaction truncation."""
import os, sys, subprocess, math
from datetime import datetime
from guard import B,D,PLAN,ROLES,read,now
import continue200
from wire import sha,save

def verify(r,plan,d):
    j=read(d/'interruption.json')
    key=j['job']
    i,n,a=key
    assert plan['id']==PLAN and key in plan['jobs'] and key not in [x['job'] for x in plan['inherited']]
    assert d==B/'runs'/i/str(n)/a/'attempt-01' and d.resolve()==d
    assert j['error']=='not completed' and j['stage']=='solve' and not j['hold'] and not j['retry']
    assert not any((d/x).exists() for x in ('grades','solved.json','official.json','assessment-error.json','audit/limit.json'))
    assert read(D/'policy.json')['turns']==200 and read(d/'job.json')==r.job(plan,key,'formal',1)
    old=read(d/'started.json')
    p=next(x for x in plan['points'] if x['id']==i)
    assert old['plan']==PLAN and not old['offline'] and [old['point'],old['repeat'],old['arm']]==key
    assert old['task']==p['task'] and old['history']==p['history_hash'] and old['base_patch']==p['patch']
    ready=read(d/'ready.json')
    assert all(ready[k]==v for k,v in old.items()) and ready['sandbox'].startswith('mot-cl-solve-')
    assert ready['sandbox'] not in subprocess.check_output(['docker','ps','-a','--format','{{.Names}}'],text=True).splitlines()
    m=read(d/'meter.json')
    assert m['failed'] and m['error']=='not completed' and not m['limit'] and not m['offline']
    assert 0<m['solver']<200 and m['solver']<=m['physical']<400
    assert len(r.host.lines(d/'audit/device/tools.jsonl'))<600
    assert 0<(datetime.fromisoformat(j['at'])-datetime.fromisoformat(read(d/'audit/solver-start.json')['at'])).total_seconds()<7200
    rows=r.host.lines(d/'physical.jsonl')
    req=[x for x in rows if x['event']=='start']
    end=[x for x in rows if x['event']!='start']
    assert len(req)==len(end)==len({x['uid'] for x in end})==m['physical']==m['logical']
    assert [x['uid'] for x in req]==[x['uid'] for x in end]
    trial=read(d/'job.json')['id']
    assert all(x['plan']==PLAN and x['trial']==trial and x['http']==200 and x['usage']
        and x['requested']==x['returned']==plan['cfg']['model'] and not x.get('unknown') for x in end)
    assert abs(math.fsum(x['charge'] for x in end)-m['spent'])<1e-7 and sum(x['tokens'] for x in end)==m['tokens']
    assert [x['step'] for x in end if x['role'] in ROLES]==list(range(m['solver']))
    assert all(x['event']=='ok' for x in end[:-1])
    last=end[-1]
    assert last['role']=='compaction' and last['event']=='error' and last['error']=='not completed'
    assert last['usage']['completion_tokens']==last['max_tokens']==16384 and last['step']==m['solver']
    assert [x['uid'] for x in r.host.lines(d/'audit/host-ledger.jsonl') if x['event'] in ('ok','error')]==[x['uid'] for x in end]
    return dict(plan=PLAN,job=key,interruptions=[sha((d/'interruption.json').read_bytes())],
        physical_sha=sha((d/'physical.jsonl').read_bytes()),meter_sha=sha((d/'meter.json').read_bytes()),
        patch_sha=sha((d/'workspace.diff').read_bytes()),uid=last['uid'],solver=m['solver'],prior_spent=m['spent'])

def load(r,plan,approved):
    for f in sorted(D.glob('precap-*.json')):
        record=read(f)['verified']
        key=tuple(record['job'])
        assert key not in approved and f.name=='precap-'+record['uid']+'.json'
        assert record==verify(r,plan,r.ds.dest(key)/'attempt-01')
        approved[key]=record['interruptions']

if __name__=='__main__':
    assert __debug__ and sys.argv[1]=='--stage'
    os.umask(0o077)
    import recover as r
    r.require_mini_off()
    assert not r.g.held()
    plan=r.cap.validate()
    d=(B/sys.argv[2]).resolve()
    assert d.is_relative_to(B/'runs') and sorted(d.parent.glob('attempt-*'))==[d]
    rec=verify(r,plan,d)
    key=rec['job']
    assert key not in read(B/'state.json')['active'] and key not in [x['job'] for x in read(r.REPAIRS)['jobs']]
    assert r.host.lines(B/'activity.jsonl') and [x['event'] for x in r.host.lines(B/'activity.jsonl') if x.get('job')==key][-1]=='failed'
    f=D/('precap-'+rec['uid']+'.json')
    if not f.exists():save(f,dict(verified=rec,at=now(),max_extra=1))
    assert read(f)['verified']==rec
    r.ds.plan=plan
    r.ds.carried={tuple(t['job']):t['score'] for t in plan['inherited']}
    load(r,plan,r.approved)
    assert r.checked_inspect(key)==('new',2)
    assert all(r.checked_inspect(t)==('failed',None) for t in plan['jobs'] if
        (r.ds.dest(t)/'attempt-01/interruption.json').exists() and read(r.ds.dest(t)/'attempt-01/interruption.json')['error'].startswith('HTTP 400') and len(list(r.ds.dest(t).glob('attempt-*')))==1 and not (r.ds.dest(t)/'attempt-01/official.json').exists())
    print('verified settled pre-cap truncation, one restart on next locked recovery, no model calls',key,rec['solver'],rec['uid'])
