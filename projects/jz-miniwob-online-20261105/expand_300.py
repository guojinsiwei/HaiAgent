"""Authorized 100 -> 300 continuation. Preserve runtime, registries, scores and ledger."""
from pathlib import Path
from contextlib import closing
import concurrent.futures,copy,json,os,sqlite3,sys,time


def expanded_manifest(original,tasks):
    result=copy.deepcopy(original)
    result['tasks']=[row for seed in range(41000,41030) for row in tasks(seed,'train')]
    result['checkpoints']=[{'after_episode':batch*10,
        'local_sources':tasks(51000+batch,'development',['form-sequence-3','search-engine','email-inbox-forward']),
        'task_validation':tasks(61000+batch,'development',['form-sequence-3','search-engine','navigate-tree'])}
        for batch in range(1,30)]
    assert result['tasks'][:100]==original['tasks']
    assert result['checkpoints'][:9]==original['checkpoints']
    result.update(per_arm=300,workers=8,metric_note='300 online scored tasks per arm; independent development seeds excluded from scoring.')
    identifiers=[t['id'] for t in result['tasks']]+[t['id'] for c in result['checkpoints'] for k in ('local_sources','task_validation') for t in c[k]]
    if len(identifiers)!=len(set(identifiers)):raise ValueError('development/training overlap')
    return result


def accounting(ledger,limit):
    with closing(sqlite3.connect(Path(ledger).resolve().as_uri()+'?mode=ro',uri=True)) as db:
        limits=dict(db.execute('SELECT name,amount FROM limits'))
        if limits.get('total')!=limit or limits.get('bucket:ablation')!=limit:raise ValueError('unexpected budget ceiling')
        return db.execute('SELECT status,COUNT(*),SUM(charge) FROM calls GROUP BY status').fetchall()


def increase_budget(config):
    """Native writer admission; update only limits, never charges or reservations."""
    from python.shared_budget import SharedBudget
    meter=SharedBudget(config)
    try:
        with meter.connect() as db:
            before=db.execute('SELECT * FROM calls ORDER BY id').fetchall()
            limits=dict(db.execute('SELECT name,amount FROM limits'))
            if limits.get('total')!=100 or limits.get('bucket:ablation')!=100:raise ValueError('expected original 100 CNY limits')
            db.execute('UPDATE limits SET amount=300 WHERE name IN (?,?)',('total','bucket:ablation'))
            if db.execute('SELECT * FROM calls ORDER BY id').fetchall()!=before:raise ValueError('ledger entries changed')
            return {'old_ceiling':100,'new_ceiling':300,'preserved_call_rows':len(before),'time':time.time()}
    finally:meter.close()


def continue_arm(native,root,plan,manifest,arm):
    armroot=root/'arms'/arm;state=native.read(armroot/'status.json')
    if state['status']!='completed' or len(state['results'])!=100 or len(state['updates'])!=9:
        raise ValueError('original 100-task phase has not completed all nine learning boundaries')
    if [r['task_id'] for r in state['results']]!=[t['id'] for t in manifest['tasks'][:100]]:
        raise ValueError('original scored tasks do not match the preserved prefix')
    native.save(armroot/'status.at-100.json',state)
    state.update(status='running',target_per_arm=300,scheduler='expand_300.py',episode_workers=2)
    native.save(armroot/'status.json',state)
    current=native.cli(plan,'runtime-config','--registry',str(armroot/'registry'),'--mode','enforce')
    checkpoints={c['after_episode']:c for c in manifest['checkpoints']}
    def learn(end):
        nonlocal current
        sources=[armroot/'episodes'/f'{i:03d}'/'batch-source.json' for i in range(end-9,end+1)]
        state['updates'].append(native.evolve(root,plan,manifest,arm,checkpoints[end],current,sources))
        current=native.cli(plan,'runtime-config','--registry',str(armroot/'registry'),'--mode','enforce')
        native.save(armroot/'status.json',state)
    def execute(index,pinned):
        try:
            native.check_stop(root)
            return native.episode(root,plan,arm,manifest['tasks'][index-1],pinned,armroot/'episodes'/f'{index:03d}')
        except BaseException as error:
            native.save(root/'ERROR-STOP.json',{'arm':arm,'index':index,'error':str(error)[-1500:]});raise
    try:
        learn(100)  # Original phase ended without a last update; this boundary now has later tasks.
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            for start in range(100,300,10):
                pending={pool.submit(execute,i,current):i for i in range(start+1,start+11)}
                for future in concurrent.futures.as_completed(pending):
                    index=pending[future];result=future.result()
                    state['results'].append({'index':index,'task_id':manifest['tasks'][index-1]['id'],
                        'official_score':result['official_score'],'version':current['registry_version_id'],
                        'policy_id':current['config']['version_id'],'result_file':str(armroot/'episodes'/f'{index:03d}'/'result.json')})
                    state['results'].sort(key=lambda r:r['index']);native.save(armroot/'status.json',state)
                if [r['index'] for r in state['results']]!=list(range(1,start+11)):raise ValueError('incomplete scored batch')
                if start+10<300:learn(start+10)
        state['status']='completed'
    except BaseException as error:
        state.update(status='stopped',error=str(error)[-1500:])
        native.save(root/'ERROR-STOP.json',{'arm':arm,'error':state['error'],'scheduler':'expand_300.py'});raise
    finally:native.save(armroot/'status.json',state)


def main(root):
    sys.path.insert(0,str(root/'runtime/ablation/online'))
    import run as native
    from plan import tasks,sha
    from parallel_run import alive
    plan,original=native.load_plan(root)
    auth=native.read(root/'expansion-authorization.json')
    if auth.get('total_ceiling_cny')!=300 or auth.get('per_arm')!=300 or auth.get('approved') is not True:
        raise ValueError('explicit expansion authorization required')
    if (root/'expansion-launch.json').exists():raise ValueError('expansion already launched')
    manifest=expanded_manifest(original,tasks)
    native.save(root/'manifest-300.json',manifest)
    native.save(root/'expansion-launch.json',{'pid':os.getpid(),'time':time.time(),'per_arm':300,'episodes':1200,
        'workers':8,'total_ceiling_cny':300,'manifest_sha256':sha(manifest),'runtime_sha256':plan['runtime_sha256']})
    phase={'status':'waiting_for_original_100','per_arm':300,'episodes':1200,'authorized_total_ceiling_cny':300,
        'active_ledger_ceiling_cny':100,'automatic_continuation':True}
    native.save(root/'expansion-status.json',phase)
    try:
        old_pid=native.read(root/'parallel-launch.json')['pid']
        while not (root/'parallel-completion.json').exists():
            native.check_stop(root)
            if not alive(old_pid) and not (root/'parallel-completion.json').exists():
                raise RuntimeError('original scheduler exited without completion')
            time.sleep(5)
        native.check_stop(root)
        for arm in manifest['arms']:
            s=native.read(root/'arms'/arm/'status.json')
            if s['status']!='completed' or len(s['results'])!=100 or len(s['updates'])!=9:
                raise ValueError('original phase incomplete; no automatic rerun')
        # Old workers and evaluator have exited; no old-config process can reopen the ledger.
        transition=increase_budget(plan['shared_budget'])
        native.save(root/'budget-expansion.json',transition)
        plan=copy.deepcopy(plan);plan['shared_budget'].update(total_limit_cny=300,bucket_limit_cny=300)
        native.save(root/'continuation-plan-300.json',plan)
        phase.update(status='running_continuation',active_ledger_ceiling_cny=300)
        native.save(root/'expansion-status.json',phase)
        sys.path[:0]=[str(Path(plan['assets'])/'deps'),plan['osworld']]
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futures=[pool.submit(continue_arm,native,root,plan,manifest,arm) for arm in manifest['arms']]
            for future in concurrent.futures.as_completed(futures):future.result()
        phase.update(status='completed',budget=accounting(plan['shared_budget']['path'],300))
    except BaseException as error:
        phase.update(status='blocked',error=str(error)[-1500:]);raise
    finally:native.save(root/'expansion-status.json',phase)


if __name__=='__main__':main(Path(sys.argv[1]).resolve())
