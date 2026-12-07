"""Switch the three learning arms to a reviewed source revision at a safe handover."""
from pathlib import Path
import json
import os
import shutil
import signal
import subprocess
import time

from switch_to_eight import HERE, alive, check_stop, children, read, recover_evaluation, save
from stream_runner import accounting


ARMS = ('full', 'without_local', 'without_task')
FILES = ('ablation/online/run.py', 'lib/experience-store.mjs', 'yz_source/python/batch_learning.py')
INCOMING = HERE / 'history-search-incoming'
ARCHIVE = HERE / 'before-history-search'
REPORT = HERE / 'history-search-deployment.json'
RUNTIME = HERE / 'runtime'
STAGED = HERE / 'runtime-history-search-stage'


def node_cli(node, runtime, *args):
    return json.loads(subprocess.check_output([node, str(runtime / 'cli.mjs'), *args], text=True))


def stage(plan):
    if not STAGED.exists():
        shutil.copytree(RUNTIME, STAGED, ignore=shutil.ignore_patterns('__pycache__'))
        for relative in FILES:
            shutil.copyfile(INCOMING / Path(relative).name, STAGED / relative)
    old = node_cli(plan['node'], RUNTIME, 'lock')
    new = node_cli(plan['node'], STAGED, 'lock')
    old_files = {row['path']:row['sha256'] for row in old['files']}
    new_files = {row['path']:row['sha256'] for row in new['files']}
    changed = {name for name in old_files.keys() | new_files.keys() if old_files.get(name)!=new_files.get(name)}
    if old['sha256']!=plan['runtime_sha256'] or changed!=set(FILES):
        raise ValueError('staged source differs outside the reviewed learning changes')
    if any((STAGED/f).read_bytes()!=(INCOMING/Path(f).name).read_bytes() for f in FILES):
        raise ValueError('staged learning files changed')
    return new['sha256']


def pending_updates(launch):
    pending=[]
    for arm in ARMS:
        d=HERE/'arms'/arm
        state=read(d/'status.json')
        if state['status']!='running':
            raise ValueError(f'{arm} is {state["status"]}')
        boundary=launch['eight_after'][arm]
        checkpoints=[*range(10,boundary+1,10),*range(boundary+8,300,8)]
        last=checkpoints[len(state['updates'])-1] if state['updates'] else 0
        pending.extend((d,p) for p in (d/'updates').iterdir()
                       if p.name.isdigit() and int(p.name)>last and not (p/'summary.json').is_file())
    return pending


def ready(launch):
    commands=[]
    for child in children(launch['pid']):
        try:
            commands.append((Path('/proc')/str(child)/'cmdline').read_bytes().split(b'\0'))
        except FileNotFoundError:
            continue
    evaluator=os.fsencode(RUNTIME/'ablation/online/evaluate.mjs')
    return all((work/'evaluation-result.json').is_file() or
               any(evaluator in cmd and os.fsencode(work/'background.json') in cmd for cmd in commands)
               for _,work in pending_updates(launch))


def launch_stream(plan, cadence, log):
    return subprocess.Popen([plan['python'],'-u',str(HERE/'stream_runner.py'),str(HERE),
        '--arms',*ARMS,'--resume','--eight-after',*(str(cadence[a]) for a in ARMS)],
        cwd=HERE,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)


def handover(plan, new_lock, launch, deadline):
    lock=HERE/'stream-runner.lock'
    pid=launch['pid']
    assert read(lock)['pid']==pid and set(launch['arms'])==set(ARMS)
    args=(Path('/proc')/str(pid)/'cmdline').read_bytes().decode().split('\0')
    assert str(HERE/'stream_runner.py') in args and str(HERE) in args
    if not ready(launch):
        return None
    os.kill(pid,signal.SIGSTOP)
    terminated=False
    try:
        proc=Path('/proc')/str(pid)/'status'
        while '\nState:\tT' not in proc.read_text():
            if time.monotonic()>deadline:
                raise TimeoutError('dispatcher did not pause')
            time.sleep(.1)
        if not ready(launch):
            return None
        while any(alive(child) for child in children(pid)):
            check_stop(HERE)
            if time.monotonic()>deadline:
                raise TimeoutError('in-flight tasks did not drain')
            time.sleep(2)
        pending=pending_updates(launch)
        if any(not (work/'evaluation-result.json').is_file() for _,work in pending):
            raise ValueError('drained evaluator has no result; original dispatcher resumed')
        for directory,work in pending:
            recover_evaluation(HERE,plan,directory,work)

        archive=ARCHIVE
        archive.mkdir(exist_ok=False)
        paths={}
        audit={}
        for arm in ARMS:
            d=HERE/'arms'/arm
            s=read(d/'status.json')
            scored={row['index'] for row in s['results']}
            for episode in (d/'episodes').iterdir():
                if episode.is_dir() and episode.name.isdigit() and int(episode.name) not in scored:
                    result=read(episode/'result.json')
                    if (result.get('official_score') is None or result.get('error') or result.get('grading_error')
                        or result.get('outcome_kind')=='engineering_failure' or not (episode/'batch-source.json').is_file()):
                        raise ValueError(f'{arm}/{episode.name} cannot be safely adopted')
            registry=d/'registry'
            store=registry/'experience-store.json'
            original=read(store)
            if original['runtime_sha256']!=plan['runtime_sha256'] or (registry/'.experience-store.lock').exists():
                raise ValueError(f'{arm} registry source pin or writer changed')
            staged=archive/f'{arm}-validation'
            staged.mkdir()
            save(staged/store.name,dict(original,runtime_sha256=new_lock))
            old_cfg=node_cli(plan['node'],RUNTIME,'runtime-config','--registry',str(registry),'--mode','enforce')
            new_cfg=node_cli(plan['node'],STAGED,'runtime-config','--registry',str(staged),'--mode','enforce')
            if dict(old_cfg,runtime_sha256=new_lock)!=new_cfg:
                raise ValueError(f'{arm} active configuration would change')
            shutil.copyfile(store,archive/f'{arm}-registry.json')
            paths[arm]=store
            audit[arm]={'scored':len(scored),'active':original['active'],'versions':len(original['versions'])}
        check_stop(HERE)
        accounting(plan['shared_budget'])
        shutil.copyfile(HERE/'plan.json',archive/'plan.json')
        shutil.copyfile(HERE/'stream-launch.json',archive/'stream-launch.json')
        new_plan=dict(plan,runtime_sha256=new_lock,resume_from_runtime_sha256=plan['runtime_sha256'])
        with (HERE/'history-search-stream.log').open('x') as log:
            os.kill(pid,signal.SIGKILL)
            terminated=True
            lock.rename(archive/'stream-runner.lock')
            try:
                RUNTIME.rename(archive/'runtime')
                STAGED.rename(RUNTIME)
                for arm, store in paths.items():
                    save(store,read(archive/f'{arm}-validation'/store.name))
                save(HERE/'plan.json',new_plan)
                child=launch_stream(new_plan,launch['eight_after'],log)
            except Exception:
                if (archive/'runtime').exists():
                    if RUNTIME.exists():
                        RUNTIME.rename(STAGED)
                    (archive/'runtime').rename(RUNTIME)
                for arm,store in paths.items():
                    save(store,read(archive/f'{arm}-registry.json'))
                save(HERE/'plan.json',plan)
                launch_stream(plan,launch['eight_after'],log)
                raise
        return {'state':'launched','pid':child.pid,'old_pid':pid,'new_runtime_sha256':new_lock,
                'previous_runtime_sha256':plan['runtime_sha256'],'arms':audit,'eight_after':launch['eight_after']}
    finally:
        if not terminated and alive(pid):
            os.kill(pid,signal.SIGCONT)


def main():
    assert HERE==Path('/data/share/lizh639/jz-live-validation-20261104/miniwob-restart-20261106')
    if REPORT.exists():
        old=read(REPORT)
        if (old.get('state')!='failed' or old.get('error')!='could not find a safe handover window'
            or ARCHIVE.exists() or not STAGED.is_dir()):
            raise ValueError('history deployment already started')
        REPORT.rename(HERE/'history-search-deployment-first-attempt.json')
    if not os.environ.get(read(HERE/'base-config.json')['api_key_env']):
        raise RuntimeError('launch through the existing credential wrapper')
    plan=read(HERE/'plan.json')
    try:
        new_lock=stage(plan)
        save(REPORT,{'state':'waiting_for_batch_handover','new_runtime_sha256':new_lock})
        deadline=time.monotonic()+3600
        while time.monotonic()<deadline:
            check_stop(HERE)
            launch_file=HERE/'stream-launch.json'
            if launch_file.exists():
                launch=read(launch_file)
                if launch.get('eight_after'):
                    result=handover(plan,new_lock,launch,deadline)
                    if result:
                        save(REPORT,result)
                        return
            time.sleep(5)
        raise TimeoutError('could not find a safe handover window')
    except Exception as error:
        save(REPORT,{'state':'failed','error':str(error)})
        raise


if __name__=='__main__':
    main()
