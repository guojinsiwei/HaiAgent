"""Restore the native solver deadline and reconcile proven ended request holds."""
import fcntl
import hashlib
import json
from pathlib import Path
import types

from storage import atomic_json
from spending import Ledger

ROOT=Path(__file__).resolve().parent
OLD_JOB_NAMES={
    'tb2-delta-recuris36-01-recuris-build-pmars',
    'tb2-delta-recuris36-02-recuris-adaptive-rejection-sampler',
    'tb2-delta-recuris36-03-recuris-caffe-cifar-10',
}


def read(path):
    return json.loads(path.read_bytes())


def digest(body):
    return hashlib.sha256(body).hexdigest()


def patch_entry():
    stamp=ROOT/'harbor-timeout-repair'
    stamp.mkdir(exist_ok=True)
    source=ROOT/'entry_harbor.py'
    original=source.read_bytes()
    ready=read(ROOT/'ready.json')
    assert ready['files'][source.name]==digest(original)
    old=b"'agents:Compact','agents:OfflineCompact')"
    new=b"'agents:Compact','agents:OfflineCompact','agents:FrozenRecuris','agents:OfflineFrozenRecuris')"
    if old not in original:
        assert original.count(new)==1
        return
    assert original.count(old)==1
    updated=original.replace(old,new,1)
    # Check the actual Harbor patch and its exact aliases without starting a task.
    namespace={'__name__':'timeout_probe'}
    exec(compile(updated,str(source),'exec'),namespace)
    namespace['original']=lambda _:900
    for arm in ('FrozenRecuris','OfflineFrozenRecuris','Compact','OfflineCompact'):
        model=types.SimpleNamespace(config=types.SimpleNamespace(
            agent=types.SimpleNamespace(import_path='agents:'+arm,name=None)))
        assert namespace['timeout'](model) is None
    stub=types.SimpleNamespace(config=types.SimpleNamespace(
        agent=types.SimpleNamespace(import_path=None,name='unrelated-agent')))
    assert namespace['timeout'](stub)==900
    with (stamp/'original-entry_harbor.py').open('xb') as backup:
        backup.write(original)
    tmp=stamp/'future-entry_harbor.py'
    tmp.write_bytes(updated)
    tmp.replace(source)
    ready['files'][source.name]=digest(updated)
    atomic_json(ROOT/'ready.json',ready)
    atomic_json(stamp/'proof.json',dict(old=digest(original),new=digest(updated),harbor='native_solver_deadline',
        verified_aliases=['FrozenRecuris','OfflineFrozenRecuris','Compact','OfflineCompact']))


def retire_confirmed():
    h=read(ROOT/'health.json')
    rows={x['job']:x for x in h['rows']}
    active={x['job'] for x in h['active']}
    assert not OLD_JOB_NAMES&active
    ledger=Ledger(ROOT/'spending.sqlite',read(ROOT/'budget-profile.json'))
    proof=ROOT/'harbor-timeout-repair/reconciled-leases.json'
    confirmed=read(proof) if proof.exists() else {}
    for job in sorted(OLD_JOB_NAMES):
        row=rows[job]
        o=row['result']
        if row['state']!='engineering_failure' or o['exception_type']!='AgentTimeoutError':
            raise RuntimeError('Unexpected worker terminal classification')
        trial=Path(o['trial'])
        lc=read(trial/'lifecycle.json')
        assert lc['attempt_id']==row['attempt_id'] and lc['stage']=='cleanup_succeeded' and not lc['failures']
        runner=read(ROOT/'attempts'/f"{row['attempt_id']}.json")
        assert runner['state']=='completed' and runner['attempt_id']==row['attempt_id']
        from recovery import owned_alive
        assert not owned_alive(runner.get('runner')) and not owned_alive(runner.get('harbor'))
        events=[json.loads(l) for l in (trial/'agent/live/provider-events.jsonl').read_text().splitlines()]
        requested={e['lease'] for e in events if e['event']=='request'}
        with ledger.db() as db:
            leases=db.execute("SELECT id,state FROM calls WHERE job=? AND state='reserved'",(job,)).fetchall()
        assert all(lease in requested for lease,_ in leases)
        for lease,_ in leases:
            ledger.settle(dict(id=lease,tokens=None))
        previous=confirmed.get(job,{}).get('unknown_leases',[])
        confirmed[job]={'attempt':row['attempt_id'],'unknown_leases':sorted(set(previous+[lease for lease,_ in leases]))}
    atomic_json(proof,confirmed)
    print(json.dumps(confirmed),flush=True)


if __name__=='__main__':
    with (ROOT/'.harbor-timeout-repair.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        patch_entry()
        retire_confirmed()
