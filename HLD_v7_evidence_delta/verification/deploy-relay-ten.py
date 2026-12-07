"""Stage ten previously untested Evidence Delta tasks with official mother scores."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HOME = Path('/mnt/sdb/home/lizh639')
PREVIOUS = HOME/'tb2-evidence-delta-relaycore-94a507f7cd4e-20261206'
MOTHER = HOME/'tb2-hld-v7-repair-recorded30-6c3b426a130b-9e0ccdc88cf6'
ROOT = HOME/'tb2-evidence-delta-relaycore-94a507f7cd4e-extra10-20261206'
VERSION = '94a507f7cd4e6ea54322295f643c2e439812cf600a853575c92d4f5c6575a4b6'
MOTHER_TREE = '6c3b426a130b829c14ad2a983536b436043f6f79a1916266bf0c7035c5699ff0'
ENDPOINT = 'https://api.relaycore.cn/v1/messages'
TASKS = ('bn-fit-modify','cancel-async-tasks','chess-best-move','cobol-modernization',
         'constraints-scheduling','distribution-search','headless-terminal','kv-store-grpc',
         'multi-source-data-merger','overfull-hbox')


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value, indent=2)+'\n')


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def verify_seal(folder):
    seal = read(folder/'ready.json')
    assert seal.get('passed', True) and seal['files']
    assert all(sha(folder/k)==v for k,v in seal['files'].items())
    return seal['files']


def patch(path, old, new):
    text = path.read_text()
    assert text.count(old)==1, (path,old)
    path.write_text(text.replace(old,new,1))


def prepare_environment(stage):
    mother_deps = MOTHER/'dependencies'
    previous_deps = PREVIOUS/'dependencies'
    mother_pins, previous_pins = map(verify_seal,(mother_deps,previous_deps))
    dependencies = stage/'dependencies'
    dependencies.mkdir()
    proxy = 'network_proxy.py'
    shutil.copy2(previous_deps/proxy,dependencies/proxy)
    pins = {proxy:previous_pins[proxy]}
    (stage/'environment-locks').mkdir()
    for task in TASKS:
        prefix = 'official/tasks/'+task
        shutil.copytree(mother_deps/prefix,dependencies/prefix,symlinks=True)
        files = {k:v for k,v in mother_pins.items() if k.startswith(prefix+'/')}
        assert files and set(files) == {
            p.relative_to(dependencies).as_posix() for p in (dependencies/prefix).rglob('*') if p.is_file()
        }
        pins.update(files)
        lock = task+'.json'
        shutil.copy2(MOTHER/'environment-locks'/lock,stage/'environment-locks'/lock)
        cache = MOTHER/'dependency-cache'/task
        target = stage/'dependency-cache'/task
        target.mkdir(parents=True)
        assert sha(cache/'dependencies.tar')==read(cache/'ready.json')['archive_sha256']
        os.link(cache/'dependencies.tar',target/'dependencies.tar')
        shutil.copy2(cache/'ready.json',target/'ready.json')
        shutil.copytree(MOTHER/'image-cache'/task,stage/'image-cache'/task)
    write(dependencies/'ready.json',{'passed':True,'files':pins})
    verify_seal(dependencies)


def stage_campaign():
    assert not ROOT.exists(), ROOT
    sealed = verify_seal(PREVIOUS)
    assert read(PREVIOUS/'health.json')['state']=='finished'
    assert set(TASKS).isdisjoint(r['task'] for r in read(PREVIOUS/'health.json')['rows'])
    assert read(MOTHER/'protocol.json')['source_trees']['hld-new']==MOTHER_TREE
    history = {r['task']:r for r in read(MOTHER/'health.json')['rows'] if r['arm']=='hld-new'}
    official = {}
    for task in TASKS:
        row = history[task]
        result = row['result']
        assert row['state']=='done' and result['engineering_clean'] and result['reward'] in (0.,1.)
        assert result['usage']['unknownUsageRequests']==0
        official[task] = dict(reward=result['reward'], trial=result['trial'],
            known_tokens=sum(result['usage'][k] for k in ('inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens')))
    assert sum(r['reward'] for r in official.values())==7
    stage = Path(tempfile.mkdtemp(prefix='.tb2-evidence-delta-extra10-',dir=HOME))
    for name in sealed:
        shutil.copy2(PREVIOUS/name,stage/name)
    (stage/'venv').symlink_to((PREVIOUS/'venv').resolve(),target_is_directory=True)
    (stage/'smoke').mkdir()
    shutil.copy2(PREVIOUS/'smoke/result.json',stage/'smoke/result.json')
    prepare_environment(stage)
    source = read(stage/'algorithm-source-lock.json')['arms']['hld-new']['sources']
    assert hashlib.sha256(json.dumps(source, sort_keys=True,separators=(',',':')).encode()).hexdigest()==VERSION
    tasks = read(MOTHER/'tasks.json')
    definitions = {r['name']:r for r in tasks['tasks']}
    tasks['tasks'] = [definitions[t] for t in TASKS]
    write(stage/'tasks.json',tasks)
    reserves = read(MOTHER/'disk-reservations.json')
    write(stage/'disk-reservations.json',{t:reserves[t] for t in TASKS})
    rows = [dict(task=t,arm='hld-new',stage='first',job='tb2-relay-evidence-delta-extra10-'+t,state='pending') for t in TASKS]
    write(stage/'claimed-pending.json',{'rows':rows})
    exp = read(stage/'experiment.json')
    assert (exp['concurrency'],exp['per_run_cny'],exp['solver_seconds'],exp['paid_attempts_per_arm_task'])==(8,20,7200,1)
    exp.update(task_count=10,trial_count=10,campaign_cny=200)
    write(stage/'experiment.json',exp)
    protocol = read(stage/'protocol.json')
    assert (protocol['endpoint'],protocol['model'],protocol['thinking'],protocol['temperature'])==(ENDPOINT,'deepseek-flash',False,0)
    assert protocol['source_trees']=={'hld-new':VERSION}
    protocol.update(selection=TASKS,total_trials=10,max_trials_with_retry=10,experiment=exp,
                    comparison='Additional tasks with seven clean mother passes and three clean mother failures.',
                    historical_campaign=str(MOTHER))
    protocol['budget']['campaign_cny'] = 200
    write(stage/'protocol.json',protocol)
    budget = read(stage/'budget-profile.json')
    assert (budget['endpoint'],budget['model'],budget['requests_per_task'],budget['tools_per_task'],
            budget['max_output_tokens'],budget['task_limit_microcny'],budget['solver_seconds'])==(ENDPOINT,'deepseek-flash',400,600,16384,20_000_000,7200)
    budget.update(campaign_limit_microcny=200_000_000,jobs=[r['job'] for r in rows])
    write(stage/'budget-profile.json',budget)
    (stage/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda name: json.loads((root/name).read_text())
    assert read('experiment.json')==read('protocol.json')['experiment']=={exp!r}
    assert [r['name'] for r in read('tasks.json')['tasks']]=={list(TASKS)!r}
    assert read('claimed-pending.json')['rows']=={rows!r}
""")
    patch(stage/'campaign.py','PORT=33910','PORT=33913')
    patch(stage/'campaign.py','port=55910','port=55913')
    patch(stage/'campaign.py','total_trials=8,retry_batches=0','total_trials=10,retry_batches=0')
    write(stage/'ready.json',{'passed':True,'files':{n:sha(stage/n) for n in sorted(sealed)}})
    assert sha(stage/'hld-new.tar.gz')==sealed['hld-new.tar.gz']
    subprocess.run([stage/'venv/bin/python','-B',stage/'campaign.py'],cwd=stage,check=True)
    write(stage/'validation.json',dict(passed=True, source_tree=VERSION, mother_tree=MOTHER_TREE,
          endpoint=ENDPOINT, runtime_sha256=sealed['hld-new.tar.gz'], selected=TASKS,
          limits=exp, historical_results=official))
    shutil.copy2(Path(__file__),stage/'deployment.py')
    stage.rename(ROOT)
    print(ROOT,flush=True)


if __name__=='__main__':
    with (HOME/'.tb2-evidence-delta-extra10-deploy.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        stage_campaign()
