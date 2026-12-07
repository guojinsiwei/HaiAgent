"""Stage a fresh five-task cohort against the December 3 review results."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HOME = Path('/mnt/sdb/home/lizh639')
PREFIX = 'tb2-evidence-delta-relaycore-94a507f7cd4e'
BASE = HOME/(PREFIX+'-next10-20261206-recovery1')
TARGET = HOME/(PREFIX+'-review5-20261206')
SOURCES = {
    'tb2-hld-v7-review-expand8-20261203': ['build-cython-ext','largest-eigenval','sqlite-with-gcov'],
    'tb2-hld-v7-review-extra5-20261203': ['tune-mjcf','code-from-image'],
}


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value,indent=2)+'\n')


def sha(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file,'sha256').hexdigest()


def stage():
    assert not TARGET.exists()
    tasks=[t for group in SOURCES.values() for t in group]
    for p in HOME.glob(PREFIX+'*/health.json'):
        assert set(tasks).isdisjoint(x['task'] for x in read(p)['rows'])
    h=read(BASE/'health.json')
    assert sum(not a['offline'] for a in h['active'])<=2
    pins=read(BASE/'ready.json')['files']
    assert read(BASE/'validation.json')['passed'] and all(sha(BASE/n)==v for n,v in pins.items())
    root=Path(tempfile.mkdtemp(prefix='.tb2-relay-review5-',dir=HOME))
    for name in pins:
        if name.endswith('.tar.gz'):
            os.link(BASE/name,root/name)
        else:
            shutil.copy2(BASE/name,root/name)
    (root/'venv').symlink_to((BASE/'venv').resolve(),target_is_directory=True)
    shutil.copytree(BASE/'smoke',root/'smoke')
    dep=root/'dependencies'
    dep.mkdir()
    proxy=BASE/'dependencies/network_proxy.py'
    proxy_pin=read(proxy.parent/'ready.json')['files'][proxy.name]
    assert sha(proxy)==proxy_pin
    shutil.copy2(proxy,dep/proxy.name)
    files={proxy.name:proxy_pin}
    (root/'environment-locks').mkdir()
    task_definitions=[]
    reserves={}
    historical={}
    definitions=read(BASE/'tasks.json')
    protocol=read(BASE/'protocol.json')
    for source, group in SOURCES.items():
        parent=HOME/source
        assert read(parent/'protocol.json')['commit']==protocol['commit']
        catalog={d['name']:d for d in read(parent/'tasks.json')['tasks']}
        parent_reserves=read(parent/'disk-reservations.json')
        rows={x['task']:x['result'] for x in read(parent/'health.json')['rows']
              if x.get('arm')=='hld-new' and x.get('result')}
        original=read(parent/'dependencies/ready.json')['files']
        for task in group:
            n='official/tasks/'+task
            old=parent/'dependencies'/n
            shutil.copytree(old,dep/n,symlinks=True)
            task_files={k:v for k,v in original.items() if k.startswith(n+'/')}
            assert task_files and all(sha(dep/k)==v for k,v in task_files.items())
            assert set(task_files)=={f.relative_to(dep).as_posix() for f in (dep/n).rglob('*') if f.is_file()}
            files.update(task_files)
            lock=task+'.json'
            shutil.copy2(parent/'environment-locks'/lock,root/'environment-locks'/lock)
            shutil.copytree(parent/'image-cache'/task,root/'image-cache'/task)
            cache=parent/'dependency-cache'/task
            target=root/'dependency-cache'/task
            target.mkdir(parents=True)
            assert sha(cache/'dependencies.tar')==read(cache/'ready.json')['archive_sha256']
            os.link(cache/'dependencies.tar',target/'dependencies.tar')
            shutil.copy2(cache/'ready.json',target/'ready.json')
            task_definitions.append(catalog[task])
            reserves[task]=parent_reserves[task]
            result=rows[task]
            assert result['reward']==1 and result['engineering_clean']
            historical[task]=dict(campaign=str(parent),reward=result['reward'],trial=result['trial'],
                usage=result.get('usage'))
    write(dep/'ready.json',dict(passed=True,files=files))
    definitions['tasks']=task_definitions
    write(root/'tasks.json',definitions)
    write(root/'disk-reservations.json',reserves)
    rows=[dict(task=t,arm='hld-new',stage='first',job='tb2-relay-evidence-delta-review5-'+t,state='pending') for t in tasks]
    write(root/'claimed-pending.json',dict(rows=rows))
    budget=read(root/'budget-profile.json')
    assert budget['endpoint']=='https://api.relaycore.cn/v1/messages' and budget['model']=='deepseek-flash'
    budget['jobs']=[x['job'] for x in rows]
    write(root/'budget-profile.json',budget)
    exp=read(root/'experiment.json')
    assert (exp['task_count'], exp['concurrency'],exp['per_run_cny'])==(5,8,20)
    protocol.update(selection=tasks,model_request_concurrency=2,historical_controls=list(SOURCES),
        comparison='December 3 review outcomes with the same official task dependencies.')
    protocol.pop('recovered_attempts',None)
    protocol.pop('source_campaign',None)
    write(root/'protocol.json',protocol)
    (root/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda name: json.loads((root/name).read_bytes())
    assert read('experiment.json')==read('protocol.json')['experiment']=={exp!r}
    assert [r['name'] for r in read('tasks.json')['tasks']]=={tasks!r}
    assert read('claimed-pending.json')['rows']=={rows!r}
""")
    for filename, changes in {
        'campaign.py': [('PORT=33917','PORT=33918'),('port=55917','port=55918')],
        'spending.py': [("WHERE state='reserved'\").fetchone()[0] >= 3:","WHERE state='reserved'\").fetchone()[0] >= 2:")],
    }.items():
        p=root/filename
        text=p.read_text()
        for old,new in changes:
            assert text.count(old)==1,old
            text=text.replace(old,new)
        p.write_text(text)
    write(root/'ready.json',dict(passed=True,files={n:sha(root/n) for n in pins}))
    subprocess.run([root/'venv/bin/python','-B',root/'campaign.py'],cwd=root,check=True)
    write(root/'validation.json',dict(passed=True,selected=tasks,historical=historical,
        worker_concurrency=8,new_request_concurrency=2,existing_campaign=str(BASE),runtime_sha256=sha(root/'hld-new.tar.gz')))
    shutil.copy2(Path(__file__),root/'deployment.py')
    root.rename(TARGET)
    print(TARGET,flush=True)


if __name__=='__main__':
    with (HOME/'.tb2-relay-review-five.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        stage()
