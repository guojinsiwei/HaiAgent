"""Create one disjoint RoyalCore Recuris queue per authorized host."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parent
PARENT='tb2-delta-recuris-paired36-relaycore-20261206'
SURFBASE=Path('/mnt/data3/surf3')/(PARENT+'-surf3')
WZ7=Path('/data/share/lizh639')/(PARENT+'-wz7-royalcore-recuris')
MODE='wz7' if ROOT==WZ7 else 'surf'
TEMPLATE=ROOT/'template' if MODE=='wz7' else SURFBASE.with_name(SURFBASE.name+'-tail-fix2')
IN=ROOT/'incoming'
SIDE_TASK='sqlite-db-truncate'
PREFIX='tb2-paired36-frozen.local/task/'
EXPECTED='64b623381cde988b4b1a21cca2ebdb3537564595a00fb72dbfa18cf0131253f9'


def read(file):
    return json.loads(file.read_bytes())


def write(file,value):
    tmp=file.with_name(file.name+'.new')
    tmp.write_text(json.dumps(value,indent=2)+'\n')
    tmp.replace(file)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def single(text,old,new):
    assert text.count(old)==1,old
    return text.replace(old,new,1)


def edit(name, old, new):
    path=ROOT/name
    path.write_text(single(path.read_text(),old,new))


def selection():
    p=read(ROOT/'royalcore-recuris-supplement-partition.json')
    plan=read(ROOT/'royalcore-recuris-supplement-plan.json')
    index={r['task']:r for r in plan['items']}
    assert not set(p['surf'])&set(p['wz7'])
    assert len(p['surf'])+len(p['wz7'])==len(index)==25
    assert set(p['surf'])|set(p['wz7'])==set(index)
    return [index[task] for task in p[MODE]]


def authorization(items):
    if MODE=='surf':
        checked=set()
        for folder in sorted(ROOT.parent.glob(SURFBASE.name+'*')):
            if folder==ROOT or not (folder/'health.json').exists():
                continue
            health=read(folder/'health.json')
            for r in health['rows']:
                if r['arm']!='recuris':
                    continue
                if (r['state']=='done' and (r.get('result') or {}).get('engineering_clean')) or r['state'] in (
                    'preflighting','preflight_admitted','paid_admitted','running','pending'):
                    checked.add(r['task'])
        assert not checked&{r['task'] for r in items}


def stage():
    assert ROOT in (WZ7,SURFBASE.with_name(SURFBASE.name+'-royalcore-recuris'))
    assert not (ROOT/'ready.json').exists()
    assert (ROOT/'metadata-complete').is_file()
    if MODE=='wz7':
        assert all((ROOT/n).is_file() for n in ('host-venv-complete','template-complete'))
    items=selection()
    authorization(items)
    ready=read(TEMPLATE/'ready.json')
    assert ready['passed'] and all(digest(TEMPLATE/name)==value for name,value in ready['files'].items())
    for name in ready['files']:
        # WZ7 paths are on one data partition, as are surf3 paths.
        os.link(TEMPLATE/name,ROOT/name) if name.endswith(('.tar.gz','-debs.tar')) else shutil.copy2(TEMPLATE/name,ROOT/name)
    for name in ('venv','smoke'):
        (ROOT/name).symlink_to((TEMPLATE/name).resolve(),target_is_directory=True)
    for name in ('dependency-cache','image-cache','environment-locks','dependencies'):
        (ROOT/name).symlink_to(IN/name,target_is_directory=True)
    shutil.copy2(TEMPLATE/'dependencies/network_proxy.py',ROOT/'dependencies/network_proxy.py')
    code=read(ROOT/'algorithm-source-lock.json')['arms']['recuris']['sources']['recuris-dsh/src/plugin.mjs']
    assert code==EXPECTED
    tasks=[]
    disk={}
    for row in items:
        task=row['task']
        assert read(ROOT/'environment-locks'/f'{task}.json')['images']['main']==row['fingerprint']
        cache=ROOT/'dependency-cache'/task
        specs=read(cache/'ready.json')
        assert (specs['bytes'],specs['archive_sha256'])==(row['cache_bytes'],row['cache_sha256'])
        test=ROOT/'dependencies/official/tasks'/task/'tests/test.sh'
        assert digest(test)==specs['test_sha256']
        toml=test.parent.parent/'task.toml'
        alias=PREFIX+task+':20251031'
        image=row['image']
        toml.write_text(single(toml.read_text(),f'docker_image = "{image}"',f'docker_image = "{alias}"'))
        c=dict(row['cfg'])
        c['environment']=dict(c['environment'],docker_image=alias)
        tasks.append(c)
        ready_path=ROOT/'image-cache'/task/'ready.json'
        shutil.copy2(ready_path,ready_path.with_name('archived-source.json'))
        disk[task]=20*2**30
    dep=ROOT/'dependencies'
    sealed={str(f.relative_to(dep)):digest(f) for f in sorted(dep.rglob('*')) if f.is_file()}
    write(dep/'ready.json',dict(passed=True,files=sealed))
    cfg=read(TEMPLATE/'tasks.json');cfg['tasks']=tasks
    write(ROOT/'tasks.json',cfg)
    count=len(tasks)
    queue=[dict(task=r['name'],arm='recuris',stage='first',job=f"tb2-rcsupp-{MODE}-{i:02d}-recuris-{r['name']}",state='pending')
           for i,r in enumerate(tasks,1)]
    write(ROOT/'claimed-pending.json',dict(rows=queue))
    profile=read(TEMPLATE/'budget-profile.json')
    assert profile['endpoint']=='https://api.relaycore.cn/v1/messages' and profile['model']=='deepseek-flash'
    assert profile['task_limit_microcny']==20_000_000 and profile['max_output_tokens']==16384
    profile.update(jobs=[r['job'] for r in queue],campaign_limit_microcny=count*20_000_000)
    write(ROOT/'budget-profile.json',profile)
    exp=read(TEMPLATE/'experiment.json')
    exp.update(task_count=count,trial_count=count,campaign_cny=count*20)
    write(ROOT/'experiment.json',exp)
    pr=read(TEMPLATE/'protocol.json')
    pr['budget']['campaign_cny']=count*20
    pr.update(experiment=exp,selection=[r['name'] for r in tasks],total_trials=count,max_trials_with_retry=count,
              model_request_concurrency=2,supplement_arm='recuris',partition=MODE)
    write(ROOT/'protocol.json',pr)
    write(ROOT/'disk-reservations.json',disk)
    write(ROOT/'migration-handoff.json',dict(partition=MODE,rows=queue))
    write(ROOT/'migration-original-images.json',{r['task']:r['image'] for r in items})
    write(ROOT/'original-failures.json',dict(purpose='RoyalCore replacements for historical scores'))
    (ROOT/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda name: json.loads((root/name).read_bytes())
    assert read('experiment.json')==read('protocol.json')['experiment']=={exp!r}
    assert [r['name'] for r in read('tasks.json')['tasks']]=={pr['selection']!r}
    assert read('claimed-pending.json')['rows']=={queue!r}
""")
    edit('campaign.py','port=55922','port=55923')
    edit('campaign.py','total_trials=2,retry_batches=0',f'total_trials={count},retry_batches=0')
    edit('tb_capacity_policy.py',"*(['external']*len(external))","*['recuris' if '-recuris-' in x['job'] else 'external' for x in external]")
    edit('campaign.py',"                        if not space_ready(row['task'],active,not row.get('preflight_ok')):",
         """                        if row.get('preflight_ok') and supplement_request_cap()<1:
                            continue
                        if not space_ready(row['task'],active,not row.get('preflight_ok')):""")
    edit('campaign.py','from spending import BudgetService','from spending import BudgetService\nfrom supplement_capacity import supplement_request_cap')
    edit('spending.py','from pathlib import Path','from pathlib import Path\nfrom supplement_capacity import supplement_request_cap')
    edit('spending.py',"WHERE state='reserved'\").fetchone()[0] >= 1:",
         "WHERE state='reserved'\").fetchone()[0] >= supplement_request_cap():")
    edit('surf3_sidecar.py',"SOCKET=ROOT/'.paired36-budget.sock'","SOCKET=ROOT/'.budget.sock'")
    assert len(os.fsencode(ROOT/'.budget.sock'))<108
    if MODE=='wz7':
        for name in ('campaign.py','tb_capacity_policy.py','image_readiness.py','pair-image-warm.py'):
            f=ROOT/name
            f.write_text(f.read_text().replace('/mnt/data4/docker/lib','/data/docker'))
        edit('surf3_sidecar.py',PREFIX+'pytorch-model-cli:20251031',PREFIX+SIDE_TASK+':20251031')
    keys=(*ready['files'],'supplement_capacity.py','royalcore-recuris-supplement-plan.json','royalcore-recuris-supplement-partition.json')
    write(ROOT/'ready.json',dict(passed=True,files={name:digest(ROOT/name) for name in keys}))
    subprocess.run([ROOT/'venv/bin/python','-B',ROOT/'campaign.py'],check=True,cwd=ROOT,timeout=120)
    write(ROOT/'validation.json',dict(passed=True,partition=MODE,source_hash=EXPECTED,paid_calls=0))
    print('staged',MODE,count,flush=True)


def warm():
    from migrate_paired36_images import warm_one
    items=selection()
    remaining={r['task']:r for r in items}
    admitted=[]
    deadline=time.monotonic()+6*3600
    while remaining and time.monotonic()<deadline:
        for task, row in list(remaining.items()):
            if warm_one(ROOT,task,row['image'],False,False):
                admitted.append(task)
                del remaining[task]
                print(task,'eligible',flush=True)
        write(ROOT/'supplement-image-status.json',dict(ready=sorted(admitted),pending=sorted(remaining)))
        if remaining:
            time.sleep(10)


if __name__=='__main__':
    mode=sys.argv[1]
    with (ROOT/f'.supplement-{mode}.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if mode=='stage':
            stage()
        elif mode=='warm':
            warm()
