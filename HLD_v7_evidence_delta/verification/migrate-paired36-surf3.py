"""Handoff unstarted TB2 jobs to surf3, preserving attempt IDs and source receipts."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time

NAME = 'tb2-delta-recuris-paired36-relaycore-20261206'
SOURCE = Path('/mnt/sdb/home/lizh639')/NAME
TARGET = Path('/mnt/data3/surf3')/(NAME+'-surf3')
SUFFIXES = ('','-engineering-solver','-engineering-verifier')
DOCKER_ROOT = '/mnt/data4/docker/lib'
GATEWAY = '172.17.0.1'
PREFIX = 'tb2-paired36-frozen.local/task/'
BUDGET_KEY = 'relaycore-dpsk-236-20261205.key'
ORIGINAL_SURF3_PYTORCH = 'sha256:2d19236650cc866ba441762e3d89edfa452756e0e4833cfdb984257d50b446e7'
INITIAL = {'adaptive-rejection-sampler','pytorch-model-cli','build-pov-ray','circuit-fibsqrt',
           'compile-compcert','make-mips-interpreter','merge-diff-arc-agi-task','query-optimize'}


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as out:
        json.dump(value,out,indent=2)
        out.write('\n')
    Path(out.name).replace(path)


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def run(args, timeout=30, check=True):
    return subprocess.run(args, check=check, text=True, capture_output=True, timeout=timeout)


def verify(root):
    pins=read(root/'ready.json')
    assert pins.get('passed')
    for name,expected in pins['files'].items():
        assert sha(root/name)==expected,name
    return pins


def patch(root, name, old, new):
    path=root/name
    text=path.read_text()
    assert old in text,name
    path.write_text(text.replace(old,new))


def source_action(mode):
    assert SOURCE.is_dir()
    for suffix in SUFFIXES:
        p=SOURCE.with_name(NAME+suffix)
        h=read(p/'health.json')
        if mode=='drain' and h['state'] not in ('drained','finished','draining'):
            process=json.loads(subprocess.check_output([sys.executable,'-B','-c',
                'import recovery,json,sys; print(json.dumps(recovery.process_identity(int(sys.argv[1]))))',
                str(h['pid'])],cwd=p,timeout=8))
            assert process==h['supervisor_identity'] and process['pid']==h['pid']
            control=p/'control.json'
            command=dict(command='drain',supervisor_identity=process,reason='pending_jobs_migration_to_surf3')
            if control.exists():
                old=read(control)
                assert old.get('command')=='drain' and old.get('supervisor_identity')==process
            else:
                write(control,command)
            print('drain requested',p,flush=True)
    if mode=='drain':
        return
    import sqlite3
    rows=[]
    origins={}
    for suffix in SUFFIXES:
        p=SOURCE.with_name(NAME+suffix)
        h=read(p/'health.json')
        assert h['state'] in ('drained','draining','finished'), (p,h['state'])
        budget=read(p/'budget-profile.json')
        with sqlite3.connect('file:'+str(p/'spending.sqlite')+'?mode=ro',uri=True) as db:
            charged={row[0] for row in db.execute('SELECT DISTINCT job FROM calls')}
        group=[]
        for row in h['rows']:
            if row['state']!='pending':
                continue
            assert not row.get('attempt_id') and row['job'] not in charged
            assert row['job'] in budget['jobs']
            assert not any(a['job']==row['job'] for a in h['active'])
            group.append(row['job'])
            rows.append({key:row[key] for key in ('task','arm','stage','job','state')})
        origins[suffix or 'main']=dict(directory=str(p),jobs=group,state=h['state'],active=h['active'],
                                      snapshot=h['updated_utc'])
    assert len(rows)==len({r['job'] for r in rows})
    manifest=dict(rows=rows,origins=origins,source=str(SOURCE),target=str(TARGET))
    receipt=SOURCE/'surf3-migration/pending-handoff.json'
    if receipt.exists():
        assert read(receipt)['rows']==rows
    else:
        write(receipt,manifest)
    print(json.dumps(read(receipt)))


def local_image(image):
    r=run(['docker','image','inspect',image],timeout=10,check=False)
    return json.loads(r.stdout)[0] if r.returncode==0 else None


def fingerprint(doc):
    keys=('Cmd','Entrypoint','Env','WorkingDir','User','Volumes','ExposedPorts','Healthcheck')
    body=dict(rootfs=doc['RootFS'],arch=doc['Architecture'],os=doc['Os'],config={k:doc['Config'].get(k) for k in keys})
    if body['config']['User']=='':
        body['config']['User']=None
    return hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()


def python_runtime():
    stage=TARGET/'incoming'
    venv=stage/'venv'
    assert (venv/'pyvenv.cfg').is_file()
    python=Path.home()/'.local/bin/python3.12'
    actual=python.resolve(strict=True)
    assert run([actual,'-c','import sys; assert sys.version_info[:2]==(3,12)']).returncode==0
    cfg=venv/'pyvenv.cfg'
    text=cfg.read_text()
    if 'home = /usr/bin' in text:
        cfg.write_text(text.replace('home = /usr/bin','home = '+str(actual.parent)))
    for name in ('python','python3','python3.12'):
        link=venv/'bin'/name
        if not link.is_symlink() or link.resolve()!=actual:
            assert not link.exists() or link.is_symlink()
            tmp=link.with_name(name+'.surf3')
            tmp.symlink_to(actual)
            tmp.replace(link)
    executable=venv/'bin/python'
    run([executable,'-c','import sys,harbor,uvicorn,pydantic; assert sys.prefix != sys.base_prefix'])
    return executable


def prepare():
    assert run(['docker','info','--format','{{.DockerRootDir}}']).stdout.strip()==DOCKER_ROOT
    assert shutil.disk_usage(DOCKER_ROOT).free>150*2**30
    cfg=json.loads(run(['docker','network','inspect','bridge','--format','{{json .IPAM.Config}}']).stdout)
    assert any(entry['Gateway']==GATEWAY for entry in cfg)
    with socket.socket() as port:
        port.bind((GATEWAY,33919))
    with socket.socket() as port:
        port.bind((GATEWAY,55919))
    python=python_runtime()
    verify(TARGET/'incoming')
    write(TARGET/'PREPARED.json',dict(python=str(python.resolve()),docker_root=DOCKER_ROOT,
        gateway=GATEWAY,model_calls=0))
    print('prepared',TARGET,flush=True)


def cache_ready(root,task):
    files=root/'dependency-cache'/task
    try:
        return (files/'dependencies.tar').stat().st_size==read(files/'ready.json')['bytes']
    except (OSError,ValueError,KeyError):
        return False


def warm_one(root, task, original, allow_pull, allow_restore):
    alias=PREFIX+original.split('/',1)[1]
    source=root/'image-cache'/task
    expected=read(root/'environment-locks'/f'{task}.json')['images']['main']
    doc=local_image(alias)
    if doc is None:
        available=local_image(original)
        if available and fingerprint(available) in expected:
            run(['docker','image','tag',available['Id'],alias])
            doc=available
            if allow_restore and task=='pytorch-model-cli' and available['Id']!=ORIGINAL_SURF3_PYTORCH:
                assert local_image(ORIGINAL_SURF3_PYTORCH), 'Previous surf3 PyTorch image missing'
                run(['docker','image','tag',ORIGINAL_SURF3_PYTORCH,original])
        elif allow_pull:
            old=read(source/'archived-source.json')
            pin=read(source/'source.json') if (source/'source.json').exists() else {}
            digest=pin.get('digest') or old.get('source_digest')
            if not digest:
                candidates=[d.split('@',1)[1] for d in old.get('repo_digests',[]) if '@sha256:' in d]
                assert len(set(candidates))==1,task
                digest=candidates[0]
            repo='docker.io/'+original.rsplit(':',1)[0]
            for candidate in (repo,repo.replace('docker.io/','docker.1ms.run/'),repo.replace('docker.io/','dockerproxy.net/')):
                ref=candidate+'@'+digest
                proc=run(['docker','image','pull',ref],timeout=280,check=False)
                if proc.returncode:
                    continue
                available=local_image(ref)
                if available and fingerprint(available) in expected:
                    run(['docker','image','tag',available['Id'],alias])
                    doc=available
                    break
    if doc is None:
        return False
    assert fingerprint(doc) in expected,(task,'installed image fingerprint')
    if not cache_ready(root,task):
        return False
    write(source/'ready.json',dict(task=task,image=alias,image_id=doc['Id'],ready=True,
        source='verified_frozen_layer_config'))
    write(root/'image-admissions'/f'{task}.json',dict(task=task,image=alias,image_id=doc['Id'],fingerprint=fingerprint(doc)))
    return True


def stage(manifest_path):
    with (TARGET/'migration.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        return stage_locked(manifest_path)


def stage_locked(manifest_path):
    assert not (TARGET/'ready.json').exists()
    assert read(TARGET/'PREPARED.json')['model_calls']==0
    incoming=TARGET/'incoming'
    seal=verify(incoming)
    manifest=read(manifest_path)
    assert manifest['source']==str(SOURCE) and manifest['target']==str(TARGET)
    queue=manifest['rows']
    assert queue and len(queue)==len({r['job'] for r in queue})
    assert all(r['state']=='pending' and r['arm'] in ('hld-new','recuris') and r['stage']=='first' for r in queue)
    selected=set(r['task'] for r in queue)
    for name in seal['files']:
        os.link(incoming/name,TARGET/name) if name.endswith('.tar.gz') else shutil.copy2(incoming/name,TARGET/name)
    for folder in ('dependencies','image-cache','environment-locks','smoke'):
        shutil.copytree(incoming/folder,TARGET/folder)
    for folder in ('dependency-cache','venv'):
        (TARGET/folder).symlink_to(incoming/folder,target_is_directory=True)
    for arm in ('hld-new','recuris'):
        f=incoming/(NAME+'-engineering-solver')/(arm+'.tar.gz')
        os.link(f,TARGET/(arm+'-retry.tar.gz'))
    verifier=incoming/(NAME+'-engineering-verifier')
    proof=read(verifier/'verifier-apt-local-path-fix/NATIVE-VERIFIED.json')
    assert sha(verifier/'verifier_setup.py')==proof['verifier_setup_sha256'] and proof['tests_executed']==6
    shutil.copy2(verifier/'verifier_setup.py',TARGET/'verifier_setup.py')
    os.link(verifier/'pytorch-verifier-debs.tar',TARGET/'pytorch-verifier-debs.tar')
    shutil.copy2(manifest_path,TARGET/'migration-handoff.json')
    for name in ('campaign.py','spending.py','dependencies/network_proxy.py'):
        patch(TARGET,name,'10.123.0.1',GATEWAY)
    for name in ('campaign.py','tb_capacity_policy.py','pair-image-warm.py','image_readiness.py'):
        patch(TARGET,name,'/var/lib/docker',DOCKER_ROOT)
    patch(TARGET,'host_agent.py',"        await env.upload_file(ROOT/(self.source_arm+'.tar.gz'),",
        "        arm=self.source_arm+('-retry' if os.environ.get('PAIRED_TASK')=='adaptive-rejection-sampler' else '')\n"
        "        await env.upload_file(ROOT/(arm+'.tar.gz'),")
    patch(TARGET,'host_agent.py','                    fingerprints[service].append(',
        "                    if content['config']['User']=='':\n                        content['config']['User']=None\n"
        '                    fingerprints[service].append(')
    patch(TARGET,'spending.py',""".fetchone()[0] >= 4:""",
        """.fetchone()[0] >= (4 if (Path(__file__).parent/'SOURCE-DRAINED').is_file() else 2):""")
    tasks=read(TARGET/'tasks.json')
    tasks['tasks']=[r for r in tasks['tasks'] if r['name'] in selected]
    dep_root=TARGET/'dependencies'
    dep_seal=read(dep_root/'ready.json')
    assert set(r['name'] for r in tasks['tasks'])==selected
    originals={}
    for task in tasks['tasks']:
        name=task['name']
        original=task['environment']['docker_image']
        assert original.startswith('alexgshaw/')
        originals[name]=original
        alias=PREFIX+original.split('/',1)[1]
        task['environment']['docker_image']=alias
        file=f'official/tasks/{name}/task.toml'
        assert sha(dep_root/file)==dep_seal['files'][file]
        patch(dep_root,file,f'docker_image = "{original}"',f'docker_image = "{alias}"')
        dep_seal['files'][file]=sha(dep_root/file)
        cache=TARGET/'image-cache'/name
        shutil.copy2(cache/'ready.json',cache/'archived-source.json')
    dep_seal['files']['network_proxy.py']=sha(dep_root/'network_proxy.py')
    write(dep_root/'ready.json',dep_seal)
    write(TARGET/'tasks.json',tasks)
    write(TARGET/'claimed-pending.json',dict(rows=queue))
    write(TARGET/'migration-original-images.json',originals)
    budget=read(TARGET/'budget-profile.json')
    count=len(queue)
    limit=count*20
    budget.update(jobs=[r['job'] for r in queue],campaign_limit_microcny=limit*1_000_000)
    write(TARGET/'budget-profile.json',budget)
    experiment=read(TARGET/'experiment.json')
    experiment.update(task_count=len(selected),trial_count=count,campaign_cny=limit)
    write(TARGET/'experiment.json',experiment)
    protocol=read(TARGET/'protocol.json')
    protocol['budget']['campaign_cny']=limit
    protocol.update(selection=[r['name'] for r in tasks['tasks']],experiment=experiment,
        total_trials=count,max_trials_with_retry=count,model_request_concurrency=4,
        source_campaign=str(SOURCE),migration_overlap_request_cap=2,container_gateway=GATEWAY,
        adaptive_rejection_sampler_retry_guard=read(incoming/(NAME+'-engineering-solver')/'protocol.json')['shared_provider_guard_sha256'])
    write(TARGET/'protocol.json',protocol)
    (TARGET/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda name: json.loads((root/name).read_bytes())
    assert read('experiment.json')==read('protocol.json')['experiment']=={experiment!r}
    assert [r['name'] for r in read('tasks.json')['tasks']]=={protocol['selection']!r}
    assert read('claimed-pending.json')['rows']=={queue!r}
""")
    patch(TARGET,'campaign.py','total_trials=72,retry_batches=0',f'total_trials={count},retry_batches=0')
    seal['files'].update({name:sha(TARGET/name) for name in (*seal['files'],'hld-new-retry.tar.gz',
        'recuris-retry.tar.gz','pytorch-verifier-debs.tar','migration-handoff.json','migration-original-images.json')})
    write(TARGET/'ready.json',seal)
    print(run([TARGET/'venv/bin/python','-B',TARGET/'campaign.py'],timeout=90).stdout,flush=True)
    write(TARGET/'validation.json',dict(passed=True,offline_paid_calls=0,
        verified_handoff_sha256=sha(TARGET/'migration-handoff.json'),pytorch_native_validation=proof))
    print('staged',count,'jobs',len(selected),'tasks',flush=True)


def warm(allow_pull=False,allow_restore=False):
    originals=read(TARGET/'migration-original-images.json')
    failures={}
    ready=[]
    for task in sorted(originals,key=lambda t: (t not in INITIAL,t)):
        try:
            if warm_one(TARGET,task,originals[task],allow_pull,allow_restore):
                ready.append(task)
        except (OSError,ValueError,AssertionError,subprocess.SubprocessError) as exc:
            failures[task]=str(exc)[:400]
    pending=sorted(set(originals)-set(ready))
    write(TARGET/'migration-image-status.json',dict(ready=ready,pending=pending,failures=failures))
    print('image/cache admitted',len(ready),'waiting',len(pending),failures,flush=True)


def supervise_warm():
    from concurrent.futures import ThreadPoolExecutor
    originals=read(TARGET/'migration-original-images.json')
    remaining=set(originals)
    jobs,not_before,errors={},{},{}
    deadline=time.monotonic()+8*3600
    with (TARGET/'migration-image-supervisor.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with ThreadPoolExecutor(max_workers=2) as pool:
            while remaining and time.monotonic()<deadline:
                now=time.monotonic()
                for task in list(jobs):
                    work=jobs[task]
                    if not work.done():
                        continue
                    try:
                        work.result()
                    except (OSError,ValueError,AssertionError,subprocess.SubprocessError) as exc:
                        errors[task]=str(exc)[:400]
                    del jobs[task]
                    not_before[task]=now+300
                for task in sorted(remaining-set(jobs)):
                    try:
                        if warm_one(TARGET,task,originals[task],False,False):
                            remaining.remove(task)
                            errors.pop(task,None)
                    except (OSError,ValueError,AssertionError,subprocess.SubprocessError) as exc:
                        errors[task]=str(exc)[:400]
                for task in sorted(remaining-set(jobs)):
                    if len(jobs)>=2:
                        break
                    if now<not_before.get(task,0):
                        continue
                    alias=PREFIX+originals[task].split('/',1)[1]
                    if local_image(alias) is None:
                        jobs[task]=pool.submit(warm_one,TARGET,task,originals[task],True,False)
                write(TARGET/'migration-image-status.json',dict(ready=sorted(set(originals)-remaining),
                    pending=sorted(remaining),pulling=sorted(jobs),failures=errors))
                if remaining:
                    time.sleep(20)


if __name__=='__main__':
    mode=sys.argv[1]
    if mode in ('drain','export'):
        source_action(mode)
    elif mode=='prepare':
        prepare()
    elif mode=='stage':
        stage(Path(sys.argv[2]))
    elif mode in ('warm','warm-pull'):
        warm(mode=='warm-pull','--restore-pytorch-tag' in sys.argv)
    elif mode=='supervise-warm':
        supervise_warm()
    else:
        raise ValueError(mode)
