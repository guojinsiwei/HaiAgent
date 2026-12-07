"""Resume the authorized online experiment without discarding scores or reservations."""
from pathlib import Path
import concurrent.futures,copy,json,sys,time,uuid


def archive(path):
    if path.exists():
        destination=path.parent.parent/'interrupted-updates'/f'{path.name}-{uuid.uuid4().hex}'
        destination.parent.mkdir(parents=True,exist_ok=True);path.rename(destination)
        return str(destination)
    return None


def run_arm(native,root,plan,manifest,arm):
    from python.runtime import RunStop
    d=root/'arms'/arm;state=native.read(d/'status.json');state.pop('error',None)
    current=native.cli(plan,'runtime-config','--registry',str(d/'registry'),'--mode','enforce')
    state.update(status='running',scheduler='resume_300.py',target_per_arm=300,episode_workers=2)
    native.save(d/'status.json',state)
    checkpoints={x['after_episode']:x for x in manifest['checkpoints']}
    def learn(end):
        nonlocal current
        work=d/'updates'/str(end)
        if work.exists():archive(work)
        sources=[d/'episodes'/f'{i:03d}'/'batch-source.json' for i in range(end-9,end+1)]
        for attempt in range(2):
            try:
                update=native.evolve(root,plan,manifest,arm,checkpoints[end],current,sources);break
            except RunStop as error:
                # Metered calls retain their reservations; never replay a GUI action.
                if attempt==0 and ('transport' in str(error).lower() or 'network' in str(error).lower()):
                    archive(work);time.sleep(3);continue
                update={'before_version':current['registry_version_id'],'after_version':current['registry_version_id'],
                    'published':False,'workflow_changed':False,'evaluation':{'status':'engineering_error',
                    'reason':str(error)[:600]},'learning':{'status':'engineering_error'}}
                native.save(work/'summary.json',update);break
        state['updates'].append(update)
        current=native.cli(plan,'runtime-config','--registry',str(d/'registry'),'--mode','enforce')
        native.save(d/'status.json',state)
    def episode(index,pinned):
        out=d/'episodes'/f'{index:03d}';job=manifest['tasks'][index-1]
        if out.exists():
            oldplan=copy.deepcopy(plan);oldplan['shared_budget'].update(total_limit_cny=100,bucket_limit_cny=100)
            result=native.read(out/'result.json');snapshot=native.read(out/'batch-source.json')
            if result.get('error') or result.get('grading_error') or result.get('official_score') is None:
                raise ValueError('existing uncommitted episode incomplete')
            if native.read(out/'run-config.json')!=native.original_base_config(root,oldplan,arm,pinned['config'],job['id'],True):
                raise ValueError('existing episode configuration differs')
            if snapshot['taskId']!=job['id'] or snapshot['collaborationEvolution']!=pinned['config'] or not snapshot.get('halted'):
                raise ValueError('existing episode snapshot is unsealed or mismatched')
            native.save(out/'resume-adoption.json',{'rerun':False})
            return result
        return native.episode(root,plan,arm,job,pinned,out)
    try:
        completed={r['index'] for r in state['results']}
        if len(completed)!=len(state['results']):raise ValueError('duplicate completed task')
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            for start in range(0,300,10):
                end=start+10;done={r['index'] for r in state['results']}
                if not set(range(1,start+1)).issubset(done):raise ValueError('earlier tasks missing')
                missing=[i for i in range(start+1,end+1) if i not in done]
                futures={pool.submit(episode,i,current):i for i in missing}
                for future in concurrent.futures.as_completed(futures):
                    i=futures[future];result=future.result()
                    state['results'].append({'index':i,'task_id':manifest['tasks'][i-1]['id'],
                        'official_score':result['official_score'],'version':current['registry_version_id'],
                        'policy_id':current['config']['version_id'],'result_file':str(d/'episodes'/f'{i:03d}'/'result.json')})
                    state['results'].sort(key=lambda row:row['index']);native.save(d/'status.json',state)
                if end<300 and len(state['updates'])<end//10:learn(end)
        state['status']='completed'
    except BaseException as error:
        state.update(status='stopped',error=str(error)[-1500:]);native.save(d/'resume-error.json',{'error':state['error']})
    finally:native.save(d/'status.json',state)


def main(root):
    sys.path[:0]=[str(root),str(root/'runtime/ablation/online')]
    import run as native
    from expand_300 import increase_budget,accounting
    plan,original=native.load_plan(root);manifest=native.read(root/'manifest-300.json')
    auth=native.read(root/'expansion-authorization.json')
    if not auth['approved'] or auth['total_ceiling_cny']!=300 or len(manifest['tasks'])!=300:raise ValueError('authorization mismatch')
    transition=increase_budget(plan['shared_budget']);native.save(root/'resume-budget-expansion.json',transition)
    plan=copy.deepcopy(plan);plan['shared_budget'].update(total_limit_cny=300,bucket_limit_cny=300)
    native.save(root/'resume-plan-300.json',plan)
    native.original_base_config=native.base_config
    def config(*args,**kwargs):
        value=native.original_base_config(*args,**kwargs);value.update(transport_recoveries=1,bounded_response_recovery=True);return value
    native.base_config=config
    def stop(r):
        if (r/'USER-STOP.json').exists() or (r/'STOP-REQUEST.json').exists():raise RuntimeError('user stop')
    native.check_stop=stop
    native.save(root/'resume-launch.json',{'pid':__import__('os').getpid(),'time':time.time(),'per_arm':300,'budget_cny':300,
        'network_recoveries':1,'per_arm_isolation':True,'old_reservations_preserved':True})
    sys.path[:0]=[str(Path(plan['assets'])/'deps'),plan['osworld']]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures=[pool.submit(run_arm,native,root,plan,manifest,arm) for arm in manifest['arms']]
        for future in concurrent.futures.as_completed(futures):future.result()
    native.save(root/'resume-completion.json',{'time':time.time(),'budget':accounting(plan['shared_budget']['path'],300)})


if __name__=='__main__':main(Path(sys.argv[1]).resolve())
