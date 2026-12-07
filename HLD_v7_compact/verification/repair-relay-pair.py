"""One replacement per invalid trial, using the original pairing and budget."""
import argparse
import collections
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time


HOME = Path('/mnt/sdb/home/lizh639')
ORIGINAL = HOME/'tb2-compact-v7-paired-relaycore-34cfee32c0e3-20261205'
ROOT = ORIGINAL.with_name(ORIGINAL.name+'-repair1')
ARM_LIMITS = {'total': 8, 'per_method': 4}
SOURCE_TREES = {
    'hld-old': '7dbb64bfec26c4c5ad358a44ad39967841c331a613507589cf9f24a9efc60053',
    'hld-new': '34cfee32c0e30e361e336b560bfbb15f64ed498605253f509637552b4985cce1',
}

TEST = """from types import SimpleNamespace as NS
import entry_harbor as entry
import agents

def trial(path):
    return NS(config=NS(agent=NS(import_path=path,name=None)))

entry.original=lambda _:900
for name, source in [('HLD','hld-old'),('OfflineHLD','hld-old'),('Compact','hld-new'),('OfflineCompact','hld-new')]:
    assert getattr(agents,name).source_arm == source
    assert entry.timeout(trial('agents:'+name)) is None, name
assert entry.timeout(trial('unrelated:Agent')) == 900
print('5 Harbor timeout and runtime-arm checks passed')
"""


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    tmp = path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(value, indent=2)+'\n')
    tmp.replace(path)


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def patch(path, old, new):
    data = path.read_text()
    assert data.count(old) == 1, (path, old)
    path.write_text(data.replace(old,new,1))


def status(state, **details):
    write(ROOT/'repair-status.json', {'state':state,'updated_utc':datetime.now(timezone.utc).isoformat(),**details})


def verify_timeout():
    subprocess.run([ROOT/'venv/bin/python','-B','-c',TEST],cwd=ROOT,check=True)


def prepare():
    assert not ROOT.exists(), ROOT
    seal = read(ORIGINAL/'ready.json')
    assert seal['passed'] and all(sha(ORIGINAL/n)==h for n,h in seal['files'].items())
    protocol = read(ORIGINAL/'protocol.json')
    assert protocol['source_trees'] == SOURCE_TREES and protocol['concurrency'] == ARM_LIMITS
    assert protocol['endpoint'] == 'https://api.relaycore.cn/v1/messages'
    assert protocol['model'] == 'deepseek-flash' and protocol['thinking'] is False and protocol['temperature'] == 0
    ROOT.mkdir(mode=0o700)
    for name in seal['files']:
        shutil.copy2(ORIGINAL/name,ROOT/name)
    for name in ('dependencies','dependency-cache','image-cache','environment-locks','venv'):
        (ROOT/name).symlink_to((ORIGINAL/name).resolve(),target_is_directory=True)
    shutil.copytree(ORIGINAL/'smoke',ROOT/'smoke')
    shutil.copy2(Path(__file__).resolve(),ROOT/'repair.py')
    entry = ROOT/'entry_harbor.py'
    patch(entry,"'agents:OfflineRecuris')","'agents:OfflineRecuris','agents:Compact','agents:OfflineCompact')")
    verify_timeout()
    write(ROOT/'timeout-fix.json', {
        'source_trees':SOURCE_TREES, 'old_entry_sha256':seal['files']['entry_harbor.py'],
        'new_entry_sha256':sha(entry),'runtime_archives':{
            n:seal['files'][n] for n in ('hld-old.tar.gz','hld-new.tar.gz')},
        'checks_passed':5,'solver_deadline_seconds':7200,
        'selection':'Replace only engineering-invalid arms after the original queue is terminal.'
    })
    status('verified_ready_to_schedule')
    print(ROOT,flush=True)


def select(rows):
    expected = {r['job']:(r['arm'],r['task']) for r in read(ORIGINAL/'claimed-pending.json')['rows']}
    assert len(rows)==len(expected)==16
    assert {r['job']:(r['arm'],r['task']) for r in rows} == expected
    assert all(r['state'] in ('done','engineering_failure') for r in rows)
    assert all(r.get('result',{}).get('engineering_clean') is True for r in rows if r['state']=='done')
    repair, preserved = [], []
    for row in rows:
        result = row['result']
        audit = {'arm':row['arm'],'task':row['task'],'job':row['job'],'attempt_id':row.get('attempt_id'),
                 'trial':result.get('trial'),'official_reward':result.get('reward'),
                 'exception_type':result.get('exception_type'),'provider':result.get('provider'),
                 'unknown_usage_requests':(result.get('usage') or {}).get('unknownUsageRequests')}
        (repair if row['state']=='engineering_failure' else preserved).append(audit)
    return repair,preserved


def configure(health):
    repair,preserved = select(health['rows'])
    if not repair:
        status('finished_no_replacements_required')
        return False
    profile = read(ORIGINAL/'budget-profile.json')
    assert (profile['requests_per_task'],profile['tools_per_task'],profile['solver_seconds'],
            profile['task_limit_microcny'],profile['campaign_limit_microcny'])==(400,600,7200,20_000_000,320_000_000)
    spending = health['spending']
    old_cost = sum(spending[k] for k in ('settled_microcny','reserved_microcny','uncertain_microcny'))
    remaining = profile['campaign_limit_microcny']-old_cost
    assert remaining == spending['remaining_microcny']
    limit = min(len(repair)*profile['task_limit_microcny'],remaining)
    assert limit >= profile['task_limit_microcny'], 'Insufficient remaining original budget'
    rows = [dict(task=r['task'],arm=r['arm'],stage='first',job=r['job']+'-repair1',state='pending') for r in repair]
    tasks = read(ORIGINAL/'tasks.json')
    wanted = {r['task'] for r in rows}
    tasks['tasks'] = [r for r in tasks['tasks'] if r['name'] in wanted]
    write(ROOT/'tasks.json',tasks)
    write(ROOT/'claimed-pending.json',{'rows':rows})
    exp=read(ORIGINAL/'experiment.json')
    exp.update(task_count=len(wanted),trial_count=len(rows),campaign_cny=limit/1_000_000)
    write(ROOT/'experiment.json',exp)
    protocol=read(ORIGINAL/'protocol.json')
    protocol.update(experiment=exp,selection=[r['name'] for r in tasks['tasks']],
                    total_trials=len(rows),max_trials_with_retry=len(rows),
                    replaces_engineering_failures_from=str(ORIGINAL))
    protocol['budget']['campaign_cny']=exp['campaign_cny']
    write(ROOT/'protocol.json',protocol)
    profile.update(campaign_limit_microcny=limit,jobs=[r['job'] for r in rows])
    write(ROOT/'budget-profile.json',profile)
    (ROOT/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda name:json.loads((root/name).read_bytes())
    assert read('experiment.json')==read('protocol.json')['experiment']=={exp!r}
    assert [t['name'] for t in read('tasks.json')['tasks']]=={protocol['selection']!r}
    assert read('claimed-pending.json')['rows']=={rows!r}
""")
    launch=ROOT/'campaign.py'
    patch(launch,'PORT=33908','PORT=33909')
    patch(launch,'port=55908','port=55909')
    patch(launch,'total_trials=16,retry_batches=0',f'total_trials={len(rows)},retry_batches=0')
    receipt={'passed':True,'source_trees':SOURCE_TREES,'endpoint':protocol['endpoint'],
             'original_root':str(ORIGINAL),'original_snapshot_utc':health['updated_utc'],
             'original_budget_snapshot':spending,'repair_budget_microcny':limit,
             'preserved':preserved,'replacements':repair,
             'arm_counts':dict(collections.Counter(r['arm'] for r in repair))}
    write(ROOT/'validation.json',receipt)
    seal=read(ORIGINAL/'ready.json')
    write(ROOT/'ready.json',{'passed':True,'files':{name:sha(ROOT/name) for name in seal['files']}})
    subprocess.run([ROOT/'venv/bin/python',launch],cwd=ROOT,check=True)
    return True


def supervise():
    with (ROOT/'repair-orchestrator.lock').open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return
        assert not (ROOT/'launch-once.marker').exists()
        deadline=time.monotonic()+3*3600
        while time.monotonic()<deadline:
            health=read(ORIGINAL/'health.json')
            if health['state']=='finished' and not health['active']:
                if configure(health):
                    status('launching_replacements')
                    subprocess.run([ROOT/'venv/bin/python',ROOT/'dispatch.py','launch'],cwd=ROOT,check=True)
                    status('replacements_launched',launch_receipt=(ROOT/'launch-receipt.txt').read_text().strip())
                return
            if health['state'] not in ('starting','running','held_low_disk'):
                raise RuntimeError('Original campaign stopped in '+health['state'])
            status('waiting_for_original',active=len(health['active']),
                   original_state=health['state'],original_snapshot_utc=health['updated_utc'],
                   known_replacement_count=sum(r['state']=='engineering_failure' for r in health['rows']))
            time.sleep(15)
        raise TimeoutError('Original campaign did not finish inside the three-hour repair window')


def schedule():
    with (ROOT/'schedule-once.marker').open('x') as marker, (ROOT/'repair-orchestrator.log').open('xb') as log:
        worker=subprocess.Popen([sys.executable,'-u',ROOT/'repair.py','supervise'],cwd=ROOT,
                                stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
        marker.write(str(worker.pid)+'\n')
    time.sleep(2)
    assert worker.poll() is None or worker.returncode==0
    print(json.dumps({'orchestrator_pid':worker.pid,**read(ROOT/'repair-status.json')}))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=('prepare','schedule','supervise'))
    mode=parser.parse_args().mode
    if mode=='prepare':
        prepare()
    elif mode=='schedule':
        schedule()
    else:
        try:
            supervise()
        except Exception as exc:
            status('repair_blocked',error=type(exc).__name__,detail=str(exc))
            raise
