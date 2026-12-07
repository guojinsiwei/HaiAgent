"""External 8-slot scheduler. Uses the unchanged pinned runtime and original budget."""
from pathlib import Path
import concurrent.futures,json,os,signal,sys,time


def load_native(root):
    sys.path.insert(0,str(root/'runtime/ablation/online'))
    import run
    return run


def alive(pid):
    try:return Path(f'/proc/{pid}/stat').read_text().split(') ',1)[1].split()[0]!='Z'
    except FileNotFoundError:return False


def adopted_episode(native,root,plan,arm,job,current,out,handover):
    """Wait for the already running worker; never rerun or overwrite its output."""
    pid=handover['workers'].get(str(out))
    deadline=time.monotonic()+1500
    while pid and alive(pid):
        native.check_stop(root)
        if time.monotonic()>deadline:raise TimeoutError('Existing episode has not finished; no duplicate execution')
        time.sleep(1)
    result=native.read(out/'result.json')
    if result.get('error') or result.get('grading_error') or result.get('official_score') is None:
        raise ValueError('Existing episode did not finish cleanly; retained for inspection')
    cfg=native.read(out/'run-config.json')
    expected=native.base_config(root,plan,arm,current['config'],job['id'],True)
    if cfg!=expected:raise ValueError('Adopted episode config differs from pinned arm configuration')
    snapshot=native.read(out/'batch-source.json')
    if snapshot['taskId']!=job['id'] or snapshot['collaborationEvolution']!=current['config'] or not snapshot.get('halted'):
        raise ValueError('Adopted episode snapshot is unsealed or has a different parent')
    native.save(out/'scheduler-adoption.json',{'old_worker_pid':pid,'runtime_unchanged':True,'rerun':False})
    return result


def run_arm(native,root,plan,manifest,arm,handover):
    armroot=root/'arms'/arm
    state=native.read(armroot/'status.json') if (armroot/'status.json').exists() else {'arm':arm,'results':[],'updates':[]}
    if state.get('updates') or len(state['results'])>=10:raise ValueError('Handover only supports the initial unlearned batch')
    for index,row in enumerate(state['results'],1):
        if row['index']!=index or row['task_id']!=manifest['tasks'][index-1]['id']:
            raise ValueError('Existing scored prefix is inconsistent')
    state.update(status='running',episode_workers=2,scheduler='parallel_run.py')
    current=native.cli(plan,'runtime-config','--registry',str(armroot/'registry'),'--mode','enforce')
    checkpoints={c['after_episode']:c for c in manifest['checkpoints']}
    def execute(index,job,pinned):
        try:
            native.check_stop(root)
            out=armroot/'episodes'/f'{index:03d}'
            if out.exists():return adopted_episode(native,root,plan,arm,job,pinned,out,handover)
            return native.episode(root,plan,arm,job,pinned,out)
        except BaseException as error:
            native.save(root/'ERROR-STOP.json',{'arm':arm,'index':index,'error':str(error)[-1500:]})
            raise
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            for start in range(0,len(manifest['tasks']),10):
                end=min(start+10,len(manifest['tasks']));done={r['index'] for r in state['results']}
                pending={pool.submit(execute,index+1,manifest['tasks'][index],current):index+1
                         for index in range(start,end) if index+1 not in done}
                for future in concurrent.futures.as_completed(pending):
                    index=pending[future];result=future.result();out=armroot/'episodes'/f'{index:03d}'
                    state['results'].append({'index':index,'task_id':manifest['tasks'][index-1]['id'],
                        'official_score':result['official_score'],'version':current['registry_version_id'],
                        'policy_id':current['config']['version_id'],'result_file':str(out/'result.json')})
                    state['results'].sort(key=lambda r:r['index']);native.save(armroot/'status.json',state)
                # Barrier: all ten grades committed before learning, no next-batch task submitted early.
                if {r['index'] for r in state['results']}!=set(range(1,end+1)):
                    raise ValueError('Batch has missing scored tasks')
                if end in checkpoints:
                    sources=[armroot/'episodes'/f'{i:03d}'/'batch-source.json' for i in range(start+1,end+1)]
                    state['updates'].append(native.evolve(root,plan,manifest,arm,checkpoints[end],current,sources))
                    current=native.cli(plan,'runtime-config','--registry',str(armroot/'registry'),'--mode','enforce')
                    native.save(armroot/'status.json',state)
        state['status']='completed'
    except BaseException as error:
        state.update(status='stopped',error=str(error)[-1500:])
        native.save(root/'ERROR-STOP.json',{'arm':arm,'error':state['error'],'scheduler':'parallel_run.py'})
        raise
    finally:native.save(armroot/'status.json',state)


def retire_old_managers(handover):
    """Only suspended dispatchers are retired, after every original worker exits."""
    if any(alive(pid) for pid in handover['workers'].values()):return False
    for pid in handover['suspended_managers']:
        try:
            args=Path(f'/proc/{pid}/cmdline').read_bytes().decode().split('\0')
            if handover['old_script'] in args and args[args.index(handover['old_script'])+1] in ('execute','arm'):
                os.kill(pid,signal.SIGKILL)
        except ProcessLookupError:pass
        except FileNotFoundError:pass
    return True


def main(root):
    native=load_native(root);plan,manifest=native.load_plan(root);native.check_stop(root)
    handover=native.read(root/'parallel-handover.json')
    if (root/'parallel-launch.json').exists():raise ValueError('Parallel scheduler already launched')
    native.save(root/'parallel-launch.json',{'pid':os.getpid(),'started':time.time(),'workers':8,'workers_per_arm':2,
        'runtime_sha256':plan['runtime_sha256'],'shared_budget':plan['shared_budget']})
    sys.path[:0]=[str(Path(plan['assets'])/'deps'),plan['osworld']]
    retired=False
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures={pool.submit(run_arm,native,root,plan,manifest,arm,handover):arm for arm in manifest['arms']}
        while futures:
            done,_=concurrent.futures.wait(futures,timeout=1,return_when=concurrent.futures.FIRST_COMPLETED)
            if not retired:
                retired=retire_old_managers(handover)
                if retired:native.save(root/'parallel-handover-complete.json',{'completed':time.time(),'old_workers_drained':True})
            for future in done:
                arm=futures.pop(future)
                try:future.result()
                except BaseException as error:
                    native.save(root/'ERROR-STOP.json',{'arm':arm,'error':str(error)[-1500:]})
    native.save(root/'parallel-completion.json',{'finished':time.time(),'budget':native.remaining(plan['shared_budget']['path'])})


if __name__=='__main__':main(Path(sys.argv[1]).resolve())
