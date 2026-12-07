"""One authorized cohort migration; preserve original evidence and ledger."""
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import time

ROOT = Path('/data/share/lizh639/jz-live-validation-20261104/osworld-six-qwen-20261107')
PY = '/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin/python'
KEY = Path('/data/share/lizh639/.runtime-secrets/taotoken-backup-20261028.key')


def read(p):return json.loads(p.read_bytes())
def write(p, value):
    tmp=p.with_suffix(p.suffix+'.tmp')
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2))
    tmp.replace(p)
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def command(pid):
    try:return Path('/proc',str(pid),'cmdline').read_bytes().replace(b'\0',b' ').decode()
    except FileNotFoundError:return ''
def alive(pid):
    try:return Path('/proc',str(pid),'stat').read_text().split(') ')[1][0]!='Z'
    except FileNotFoundError:return False
def ledger():
    with sqlite3.connect(ROOT/'budget.sqlite') as db:
        rows=db.execute('SELECT * FROM calls ORDER BY id').fetchall()
        return {'calls':len(rows),'calls_sha256':hashlib.sha256(json.dumps(rows).encode()).hexdigest(),
                'limits':db.execute('SELECT * FROM limits ORDER BY name').fetchall(),
                'by_status':db.execute('SELECT status,count(*),sum(charge) FROM calls GROUP BY status').fetchall()}
def stopped():
    if (ROOT/'USER-STOP.json').exists():raise RuntimeError('user_stop')


def main():
    lock=(ROOT/'maintenance/protocol-v2-deploy.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    stopped()
    stage=ROOT/'maintenance/protocol-v2-stage'
    archive=ROOT/'protocol-v1-invalidated'
    if archive.exists():raise RuntimeError('migration already started; reconcile explicitly')
    assert read(ROOT/'maintenance/protocol-v2-native-tests.json')['code']==0
    assert read(ROOT/'maintenance/protocol-v2-linux-tests.json')[0]['code']==0
    oldplan=read(ROOT/'prepared/plan.json')
    oldconfig=read(ROOT/'prepared/baseline.json')
    sys.path.insert(0,str(stage/'runtime'))
    from additive.prepare import prepare,verify_prepared
    from additive.config import ARMS
    plan=prepare(stage/'prepared',oldplan['model'],tasks=oldplan['tasks'],limits=oldconfig['limits'])
    verify_prepared(stage/'prepared')
    assert plan['tasks']==oldplan['tasks']
    launch=read(ROOT/'launch.json')
    workers=launch['workers']
    assert set(workers)==set(ARMS)
    assert all(str(ROOT) in command(pid) and ('additive.launch arm' in command(pid)
               or 'maintenance/resume_arm.py' in command(pid)) for pid in workers.values() if alive(pid))
    # Inspect only the CPU containers of the six active desktops. Old GLM is
    # stopped and no other scheduler uses this provider's experiment label.
    containers=[]
    ids=subprocess.check_output(['docker','ps','-q','--filter','label=org.jz.experiment=osworld-online-cpu-200'],text=True).split()
    if len(ids)>6:raise RuntimeError('ambiguous CPU container ownership')
    for cid in ids:
        item=json.loads(subprocess.check_output(['docker','inspect',cid],text=True))[0]
        host=item['HostConfig']
        assert host['Runtime']=='runc' and not host.get('DeviceRequests')
        assert item['Config']['Labels'].get('org.jz.experiment')=='osworld-online-cpu-200'
        containers.append(item)
    state={'status':'deploying','requested_by_user':True,'at':now(),'deployment_pid':os.getpid(),
           'old_source':oldplan['source_sha256'],'new_source':plan['source_sha256'],
           'workers':workers,'containers_before':[c['Id'] for c in containers],
           'ledger_before':ledger(),'scope':'uniform protocol-v2; same frozen tasks and original ledger'}
    write(ROOT/'maintenance/protocol-migration.json',state)
    archive.mkdir()
    # Stop admission before interrupting the six known workers. No user stop
    # marker is created or removed, and unrelated process groups are untouched.
    manager=launch['pid']
    if alive(manager):
        assert str(ROOT) in command(manager) and 'additive.launch launch' in command(manager)
        os.kill(manager,signal.SIGSTOP)
    for pid in workers.values():
        if alive(pid):os.kill(pid,signal.SIGINT)
    until=time.monotonic()+20
    while time.monotonic()<until and any(alive(p) for p in workers.values()):time.sleep(.5)
    for pid in workers.values():
        if alive(pid):os.kill(pid,signal.SIGTERM)
    time.sleep(2)
    assert not any(alive(p) for p in workers.values())
    if alive(manager):
        os.kill(manager,signal.SIGTERM)
        os.kill(manager,signal.SIGCONT)
    # SIGINT normally closes the owned desktop. A constructor interrupted before
    # ownership returned may leave its captured container; stop without deletion.
    stopped_containers=[]
    for item in containers:
        p=subprocess.run(['docker','inspect',item['Id']],capture_output=True,text=True)
        if p.returncode==0 and json.loads(p.stdout)[0]['State']['Running']:
            subprocess.run(['docker','stop','--time','10',item['Id']],check=True,capture_output=True)
            stopped_containers.append(item['Id'])
    write(archive/'containers-before.json',containers)
    invalidation=[]
    for arm in ARMS:
        folder=ROOT/'arms'/arm
        report=read(folder/'train/status.json') if (folder/'train/status.json').exists() else {}
        reg=read(folder/'train/registry/registry.json')
        # No published descendant may silently carry invalidated source data.
        published=[h for h in reg['history'] if h.get('status')=='published']
        for case in sorted((folder/'train').glob('task-*')):
            tf=case/'episode/trajectory.json';rf=case/'episode/result.json'
            trajectory=read(tf) if tf.exists() else {}
            result=read(rf) if rf.exists() else None
            exposed=any(e.get('input',{}).get('protocol_error') or e.get('protocol_error')
                        for e in trajectory.get('events',[]))
            invalidation.append({'arm':arm,'case':case.name,'task_id':trajectory.get('task_id'),
                'original_result':result,'protocol_repair_exposed':exposed,
                'reason':'protocol_failure' if result and result['status']=='model_protocol_failure' else
                         'protocol_repair_exposed' if exposed else
                         'interrupted_at_authorized_migration' if not result or result['status']=='running' else
                         'old_protocol_cohort_excluded_for_uniform_paired_restart',
                'valid_for_new_cohort':False})
        write(folder/'INVALIDATED.json',{'at':now(),'reason':'authorized uniform protocol-v2 restart',
              'original_status':report,'old_active_version':reg['active_version_id'],
              'published_descendants_excluded':published,'no_transfer_to_new_registry':True})
    # All old scores and learning logs remain addressable in this archive.
    names=['runtime','prepared','arms','env-cache','preflight','preflight.json',
           'launch.json','launch.lock','exit.json','manager.log']+[a+'.log' for a in ARMS]
    for name in names:
        path=ROOT/name
        if path.exists():path.rename(archive/name)
    write(archive/'INVALIDATION.json',{'at':now(),'rows':invalidation,
          'old_source_sha256':oldplan['source_sha256'],'new_source_sha256':plan['source_sha256'],
          'same_task_content_and_order':True,'original_ledger_retained':True,
          'all_old_experience_candidates_and_versions_archived':True,
          'stopped_containers':stopped_containers})
    (stage/'runtime').rename(ROOT/'runtime')
    (stage/'prepared').rename(ROOT/'prepared')
    after=ledger()
    assert after['limits']==state['ledger_before']['limits']
    assert after['calls']>=state['ledger_before']['calls']
    state.update(status='deploying',phase='preflight',archive=str(archive),invalidated_cases=len(invalidation),ledger_after=after,at=now())
    write(ROOT/'maintenance/protocol-migration.json',state)
    # Fresh process avoids any imported staging modules; new pinned production
    # CPU readiness and real metered image/JSON transport are tested together.
    environment=read(ROOT/'cpu-pin.json')['environment']
    limits=dict(after['limits']);budget=limits['total']
    assert limits['bucket:six-qwen']==budget and budget<=1000
    env=dict(os.environ,PYTHONPATH=str(ROOT/'runtime')+':'+str(ROOT/'runtime/yz_source'),
             PATH=str(Path(PY).parent)+':'+os.environ['PATH'])
    command_base=[PY,'-u','-m','additive.launch']
    args=['--root',str(ROOT),'--environment',environment,'--budget',str(budget),'--key-file',str(KEY)]
    stopped()
    with (ROOT/'maintenance/protocol-v2-preflight.log').open('x') as log:
        subprocess.run(command_base+['probe']+args,cwd=ROOT/'runtime',env=env,
                       stdout=log,stderr=subprocess.STDOUT,timeout=900,check=True)
    stopped()
    with (ROOT/'manager.log').open('x') as log:
        process=subprocess.Popen(command_base+['launch']+args,cwd=ROOT/'runtime',env=env,
                                 stdout=log,stderr=subprocess.STDOUT,start_new_session=True,stdin=subprocess.DEVNULL)
    until=time.monotonic()+15
    while time.monotonic()<until and not (ROOT/'launch.json').exists():time.sleep(.25)
    current=read(ROOT/'launch.json')
    assert current['pid']==process.pid and set(current['workers'])==set(ARMS)
    assert all(alive(p) for p in current['workers'].values())
    state.update(status='completed',at=now(),launch=current,
                 prepared_sha256=hashlib.sha256((ROOT/'prepared/plan.json').read_bytes()).hexdigest(),
                 preflight=read(ROOT/'preflight.json'),ledger_after=ledger())
    write(ROOT/'maintenance/protocol-migration.json',state)
    print(json.dumps(state,ensure_ascii=False),flush=True)


if __name__=='__main__':
    try:main()
    except BaseException as error:
        path=ROOT/'maintenance/protocol-migration.json'
        state=read(path) if path.exists() else {}
        state.update(status='deployment_error',at=now(),error=type(error).__name__+': '+str(error))
        write(path,state)
        raise
