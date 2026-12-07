"""Archive zero-effect Harbor import failures and resume the same charge ledger."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys

from recovery import completed_attempt, owned_alive
from storage import atomic_json, supervisor_lock

ROOT=Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_bytes())


def add_after_drain(health,archive):
    extra=read(ROOT/'migration-after-drain-supplement.json')
    row=extra['row']
    assert (row['task'],row['arm'],row['state'])==('adaptive-rejection-sampler','recuris','pending')
    assert extra['source_state']=='drained' and extra['unpaid_preflight']['engineering_clean']
    assert row['job'].endswith('-engineering1')
    assert extra['source']=='/mnt/sdb/home/lizh639/tb2-delta-recuris-paired36-relaycore-20261206-engineering-solver'
    prior=read(ROOT/'migration-handoff.json')
    assert any(a['job']==row['job'] and a['offline'] for a in prior['origins']['-engineering-solver']['active'])
    assert row['job'] not in {r['job'] for r in health['rows']}
    queue=read(ROOT/'claimed-pending.json')['rows']
    assert len(queue)==len(health['rows'])
    backup=('claimed-pending.json','migration-handoff.json','experiment.json','protocol.json','budget-profile.json',
            'experiment.py','campaign.py','ready.json','validation.json')
    for name in backup:
        (archive/name).write_bytes((ROOT/name).read_bytes())
    count=len(queue)+1
    queue.append(row)
    health['rows'].append(dict(row))
    atomic_json(ROOT/'claimed-pending.json',dict(rows=queue))
    prior['rows']=queue
    prior['after_drain_supplement']=extra
    atomic_json(ROOT/'migration-handoff.json',prior)
    experiment=read(ROOT/'experiment.json')
    experiment.update(trial_count=count,campaign_cny=count*20)
    atomic_json(ROOT/'experiment.json',experiment)
    protocol=read(ROOT/'protocol.json')
    protocol['budget']['campaign_cny']=count*20
    protocol.update(experiment=experiment,total_trials=count,max_trials_with_retry=count)
    atomic_json(ROOT/'protocol.json',protocol)
    budget=read(ROOT/'budget-profile.json')
    budget.update(jobs=[r['job'] for r in queue],campaign_limit_microcny=count*20_000_000)
    atomic_json(ROOT/'budget-profile.json',budget)
    (ROOT/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda name: json.loads((root/name).read_bytes())
    assert read('experiment.json')==read('protocol.json')['experiment']=={experiment!r}
    assert [r['name'] for r in read('tasks.json')['tasks']]=={protocol['selection']!r}
    assert read('claimed-pending.json')['rows']=={queue!r}
""")
    campaign=ROOT/'campaign.py'
    text=campaign.read_text()
    assert text.count(f'total_trials={count-1},retry_batches=0')==1
    campaign.write_text(text.replace(f'total_trials={count-1},retry_batches=0',
        f'total_trials={count},retry_batches=0',1))
    seal=read(ROOT/'ready.json')
    for name in backup[:-2]:
        seal['files'][name]=hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
    atomic_json(ROOT/'ready.json',seal)
    validation=read(ROOT/'validation.json')
    validation['verified_handoff_sha256']=seal['files']['migration-handoff.json']
    atomic_json(ROOT/'validation.json',validation)
    print('Included source preflight completed after drain',row['job'],flush=True)


def prepare():
    evidence=read(ROOT/'SURF3-NATIVE-VERIFIED.json')
    assert evidence['paid_calls']==0 and evidence['trial']['engineering_clean']
    assert read(ROOT/'SURF3-RELAY-SIDECAR-VERIFY.json')['paid_calls']==0
    health=read(ROOT/'health.json')
    admissions=read(ROOT/'admissions.json')
    assert health==admissions and health['state']=='drained' and not health['active']
    assert not owned_alive(health['supervisor_identity'])
    assert read(ROOT/'control.json')['supervisor_identity']==health['supervisor_identity']
    assert (ROOT/'launch-once.marker').is_file()
    with sqlite3.connect('file:'+str(ROOT/'spending.sqlite')+'?mode=ro',uri=True) as db:
        assert db.execute('SELECT count(*) FROM calls').fetchone()[0]==0

    removed=[]
    for row in health['rows']:
        if row['state']=='pending':
            assert not row.get('attempt_id')
            continue
        result=row.get('result',{})
        assert row['state']=='engineering_failure' and row['admission_offline'] and not row.get('attempt_id')
        assert result.get('paid_calls')==0 and result['preflight_failure_reason']=='missing_unique_trial'
        assert completed_attempt(ROOT,row,True)
        name='preflight-'+row['job']
        path=ROOT/(name+'.log')
        assert 'GLIBC_2.33' in path.read_text() and 'cryptography' in path.read_text()
        assert not list((ROOT/'preflight'/name).glob('*/config.json'))
        removed.append((row,path))

    archive=ROOT/'surf3-glibc-first-pass'
    archive.mkdir()
    atomic_json(archive/'before-health.json',health)
    add_after_drain(health,archive)
    for row,path in removed:
        path.rename(archive/path.name)
        keep={k:row[k] for k in ('task','arm','stage','job')}
        row.clear()
        row.update(keep,state='pending')
    atomic_json(archive/'reconciliation.json',dict(requeued=len(removed),old_paid_calls=0))
    atomic_json(ROOT/'admissions.json',health)
    atomic_json(ROOT/'health.json',health)
    print('Requeued zero-effect preflights',len(removed),flush=True)


def resume():
    key=Path.home()/'.config/hld-benchmark-credentials/relaycore-dpsk-236-20261205.key'
    file=key.lstat()
    assert stat.S_ISREG(file.st_mode) and stat.S_IMODE(file.st_mode)==0o600 and file.st_uid==os.getuid()
    secret=key.read_text().strip()
    assert secret.startswith('sk-') and not any(c.isspace() for c in secret)
    env={name:value for name,value in os.environ.items() if 'API_KEY' not in name}
    proc=subprocess.run([sys.executable,'-B',ROOT/'campaign.py','--resume'],cwd=ROOT,env=env,
                        input=json.dumps(dict(key=secret))+'\n',text=True,capture_output=True,timeout=100)
    output=(proc.stdout+proc.stderr).replace(secret,'[redacted]')
    (ROOT/'resume-glibc-receipt.txt').write_text(output)
    print(output,flush=True)
    proc.check_returncode()


if __name__=='__main__':
    with (ROOT/'surf3-glibc-resume.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with supervisor_lock(ROOT):
            prepare()
        resume()
