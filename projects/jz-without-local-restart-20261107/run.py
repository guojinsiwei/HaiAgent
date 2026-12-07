"""Four independent online streams; explicit launch only; all calls share the old ledger."""
from pathlib import Path
import argparse,concurrent.futures,copy,json,os,subprocess,sys,time,uuid
from plan import ARMS,build_manifest,encoded,remaining,sha,validate_manifest

RUNTIME=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(RUNTIME/'yz_source'))


def read(path):return json.loads(Path(path).read_bytes())


def save(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.'+uuid.uuid4().hex+'.tmp');tmp.write_bytes(encoded(value))
    for retry in range(8):
        try:tmp.replace(path);break
        except PermissionError:
            if os.name!='nt' or retry==7:raise
            time.sleep(.01*2**retry)


def cli(plan,*args):
    return json.loads(subprocess.check_output([plan['node'],str(RUNTIME/'cli.mjs'),*args],text=True,encoding='utf-8'))


def check_stop(root):
    for name in ('USER-STOP.json','STOP-REQUEST.json','ERROR-STOP.json'):
        if (root/name).exists():raise RuntimeError('Run stopped: '+name)


def load_plan(root):
    plan=read(root/'plan.json');manifest=read(root/'manifest.json')
    validate_manifest(manifest)
    if plan['manifest_sha256']!=sha(manifest):raise ValueError('manifest pin changed')
    if cli(plan,'lock')['sha256']!=plan['runtime_sha256']:raise ValueError('runtime pin changed')
    if sha(read(root/'base-config.json'))!=plan['base_config_sha256']:raise ValueError('base config pin changed')
    if str(RUNTIME.resolve())!=plan['runtime']:raise ValueError('runtime path changed')
    remaining(plan['shared_budget']['path'])
    return plan,manifest


def env_settings(plan):
    env=os.environ.copy();assets=Path(plan['assets'])
    env['PYTHONPATH']=os.pathsep.join([str(assets/'deps'),str(RUNTIME/'yz_source'),plan['osworld']])
    env['PLAYWRIGHT_BROWSERS_PATH']=str(assets/'browsers')
    env['MINIWOB_URL']=(assets/'miniwob-frozen/miniwob/html/miniwob').as_uri()+'/'
    env['PATH']=str(Path(plan['node']).parent)+os.pathsep+env.get('PATH','')
    return env


def base_config(root,plan,arm,current,task_id,live):
    from python.online_ablation import validate_active_mask
    initial=read(root/'arms'/arm/'initial.json')['config']
    validate_active_mask(arm,current,initial)
    cfg=read(root/'base-config.json')
    for key in ('api_key','provider_key_file','context_evolution','harness_evolution','collaboration_registry'):
        cfg.pop(key,None)
    cfg.update(task_id=task_id,allow_live=live,monetary_limits_disabled=False,
        budget_cny=plan['shared_budget']['bucket_limit_cny'],
        max_steps=20,max_requests=80,max_seconds=900,transport_recoveries=0,
        role_reasoning_effort='low',solver_reasoning_effort='low',output_recovery_reasoning_effort='low',
        task_memory_enabled=arm!='without_local',collaboration_evolution=current,
        collaboration_source_sha256=plan['runtime_sha256'],collaboration_learning={'enabled':False},
        online_ablation_arm=arm,gui_sync={'enabled':False},shared_budget=plan['shared_budget'],
        transport_gate_directory=str(root/'control/transport'),controller_gate_directory=str(root/'control/controller'),
        provider_hold_file=str(root/'provider-hold.json'))
    return cfg


def worker(config_file,job_file,out,node):
    from python.suz_agent import SUZAgent
    from python.miniwob_adapter import MiniwobEnvironment
    from python.run_osworld import run_task
    from python.collaboration_learning import _bytes
    cfg=read(config_file);job=read(job_file);out=Path(out);out.mkdir(exist_ok=False)
    if cfg.get('allow_live') is not True:raise ValueError('live episode disabled')
    save(out/'run-config.json',cfg)
    if 'task_file' in job:
        from osworld_episode import run_episode
        return run_episode(cfg,job,out,node)
    env=None;agent=None
    try:
        env=MiniwobEnvironment(job['name'],job['seed']);agent=SUZAgent(cfg,out,node=node)
        task={'id':job['id'],'instruction':''}
        result=run_task(agent,env,task,out);save(out/'task.json',task)
        if result.get('error') or result.get('grading_error') or result.get('official_score') is None:
            raise RuntimeError('Incomplete episode; no automatic retry: '+str(result.get('error') or result.get('grading_error')))
        snapshot=read(out/'controller.json')
        # Official score remains in result.json; the learner receives only this sealed snapshot.
        (out/'batch-source.json').write_bytes(_bytes(snapshot))
    finally:
        if agent:agent.close()
        if env:env.close()


def episode(root,plan,arm,job,current,out):
    check_stop(root)
    config=base_config(root,plan,arm,current['config'],job['id'],True)
    cfgfile=out.with_suffix('.config.json');jobfile=out.with_suffix('.task.json')
    save(cfgfile,config);save(jobfile,job)
    logfile=out.with_suffix('.log')
    for attempt in range(2):
        with logfile.open('w',encoding='utf-8') as log:
            proc=subprocess.run([plan['python'],str(Path(__file__).resolve()),'worker',str(cfgfile),str(jobfile),str(out),plan['node']],
                env=env_settings(plan),stdout=log,stderr=subprocess.STDOUT)
        if proc.returncode==0:break
        resultfile=out/'result.json'
        failed=read(resultfile) if resultfile.exists() else {}
        error=str(failed.get('error'))
        startup_error=('Chrome DevTools websocket server not ready' in error or
                       'desktop startup did not reach a nonblack stable frame' in error)
        if (attempt or not startup_error or failed.get('outcome_kind')!='engineering_failure' or
                failed.get('model_requests')!=0 or failed.get('executed_batches')!=0 or
                (out/'cost-ledger.jsonl').exists() or (out/'model-responses.jsonl').exists()):
            proc.check_returncode()
        check_stop(root)
        archive=out.parent/'startup-retries'/f'{out.name}-{uuid.uuid4().hex}'
        archive.parent.mkdir(exist_ok=True)
        out.rename(archive)
        logfile.rename(archive/'worker.log')
        time.sleep(3)
    check_stop(root)
    result=read(out/'result.json')
    if read(out/'batch-source.json')['collaborationEvolution']!=current['config']:
        raise ValueError('episode did not inherit its pinned active version')
    return result


def version(value):
    return {k:value[k] for k in ('id','policy_id','experiences','workflow','execution_policy') if k in value}


def prepare_suite(root,plan,arm,checkpoint,current,candidate,work,manifest=None):
    """Probe cumulative development evidence, then collect bounded fresh sources.

    Historical sources must have the same runtime and parent configuration. Their
    candidate exposure is recomputed from original frozen prefixes at every use.
    """
    from python.main_workflow_trace import freeze_main_trace
    from python.main_workflow_evaluation import main_preflight
    from baseline_sampling import sample_baseline
    registry=cli(plan,'status','--registry',str(root/'arms'/arm/'registry'))
    parent=registry['versions'][candidate['parent']]
    if parent['id']!=current['registry_version_id']:raise ValueError('stale evaluation parent')
    checkpoints=(manifest or {}).get('checkpoints',[checkpoint])
    forbidden={row['id'] for row in (manifest or {}).get('tasks',[])}
    forbidden.update(row['id'] for point in checkpoints for row in point['task_validation'])
    forbidden.update(candidate.get('training_tasks',[]))
    pool=[];rejections=[];seen=set();new_sources=0
    def covered():
        return {r['case']['kind'] for r in pool}=={'normal','failure'} and any(r['exposed'] for r in pool)
    def collect(point,i,job,out,reused):
        if str(out.resolve()) in seen:return
        seen.add(str(out.resolve()))
        try:
            if job.get('split')!='development' or job['id'] in forbidden:
                raise ValueError('local source overlaps training or task-validation data')
            if not out.resolve().is_relative_to((root/'arms'/arm/'updates').resolve()):
                raise ValueError('local source is outside this arm')
            cfg=read(out/'run-config.json');snapshot=read(out/'batch-source.json');result=read(out/'result.json')
            if read(out.with_suffix('.task.json'))!=job or cfg.get('task_id')!=job['id'] or snapshot.get('taskId')!=job['id']:
                raise ValueError('development source identity changed')
            if (cfg.get('collaboration_source_sha256')!=plan['runtime_sha256'] or
                cfg.get('collaboration_evolution')!=current['config'] or
                snapshot.get('collaborationEvolution')!=current['config'] or cfg.get('online_ablation_arm')!=arm):
                raise ValueError('development source runtime/parent/arm differs')
            if result.get('error') or result.get('grading_error') or result.get('official_score') is None or not snapshot.get('halted'):
                raise ValueError('development source is incomplete')
        except (ValueError,OSError) as error:
            rejections.append({'source':str(out),'reason':str(error)});return
        for trace in sorted((out/'main-workflow-traces').glob('F*'),key=lambda p:int(p.name[1:])):
            source_tag=sha({'source':str(out.resolve())})[:10]
            case_id=f"dev-{point['after_episode']}-{i}-{source_tag}-{trace.name}"
            directory=work/'sampling'/case_id;directory.mkdir(parents=True)
            fixture=directory/'fixture'
            try:freeze_main_trace(out,trace.name,fixture)
            except (ValueError,OSError) as error:
                save(directory/'freeze-rejected.json',{'reason':str(error)});continue
            case={'case_id':case_id,'task_id':job['id'],'kind':'normal','role':'main_workflow',
                'intervention_scope':'main_workflow','fixture_dir':str(fixture),
                'expect':{'checks':[{'path':'state.mainWorkflowExecution.status','equals':'waiting_observation'}]}}
            request={'schema_version':1,'case':case,'task_level':False,'arm':'baseline','version':version(parent),
                'runtime_sha256':plan['runtime_sha256'],'output_dir':str(directory/'baseline'),
                'budget_cny':2,'allow_live':True,'node':plan['node'],'base_dir':str(work)}
            try:
                result=sample_baseline(request,directory/'baseline')
                if not result['eligible']:continue
                case.update(kind=result['kind'],expect=result['expect'])
                probe_request=copy.deepcopy(request)
                probe_request.update(arm='candidate',version=version(candidate),output_dir=str(directory/'candidate'))
                (directory/'candidate').mkdir()
                probe=main_preflight(probe_request,directory/'candidate')
                pool.append({'case':case,'exposed':probe['stopped_on_input_change'],
                    'source':str(out),'source_checkpoint':point['after_episode'],'reused_source':reused})
            except ValueError as error:
                save(directory/'sampling-rejected.json',{'reason':str(error)})
    # Read only predeclared local-development runs from earlier learning
    # boundaries. Scored episodes and task-validation runs are never sampled.
    for point in sorted(checkpoints,key=lambda row:row['after_episode']):
        if point['after_episode']>checkpoint['after_episode']:continue
        for i,job in enumerate(point['local_sources']):
            previous=root/'arms'/arm/'updates'/str(point['after_episode'])
            choices=[previous/f'local-source-{i}',
                     *(previous/'evaluations'/lane/f'local-source-{i}' for lane in ('task','workflow'))]
            for out in choices:
                if out.exists() and out.parent!=work:
                    collect(point,i,job,out,True)
                    if any(row['case']['task_id']==job['id'] for row in pool):break
        if covered():break
    if not covered():
        for i,job in enumerate(checkpoint['local_sources']):
            if job.get('split')!='development' or job['id'] in forbidden:
                raise ValueError('current local source overlaps training or task-validation data')
            out=work/f'local-source-{i}'
            if not out.exists():episode(root,plan,arm,job,current,out);new_sources+=1
            collect(checkpoint,i,job,out,False)
            if covered():break
    save(work/'local-pool.json',pool)
    save(work/'coverage-sampling.json',{'candidate_id':candidate['id'],'parent_id':parent['id'],
        'new_development_episodes':new_sources,'reused_cases':sum(r['reused_source'] for r in pool),
        'normal_cases':sum(r['case']['kind']=='normal' for r in pool),
        'failure_cases':sum(r['case']['kind']=='failure' for r in pool),
        'exposed_cases':sum(r['exposed'] for r in pool),'rejected_sources':rejections})
    local=[]
    for kind in ('normal','failure'):
        group=[r for r in pool if r['case']['kind']==kind]
        exposed=[r for r in group if r['exposed']];control=[r for r in group if not r['exposed']]
        chosen=(exposed[:1]+control[:1]) if exposed and control else group[:2]
        local.extend(r['case'] for r in chosen)
    if {c['kind'] for c in local}!={'normal','failure'} or not any(r['exposed'] for r in pool):
        return None
    cfg=base_config(root,plan,arm,current['config'],'development',True)
    save(work/'evaluation-config.json',cfg)
    suite={'schema_version':1,'local_cases':local,'task_cases':[]}
    for i,job in enumerate(checkpoint['task_validation']):
        from osworld_episode import environment,task_spec
        taskfile=work/f'validation-{i}.json';save(taskfile,task_spec(job))
        suite['task_cases'].append({'case_id':f'validation-{i}','task_id':job['id'],'adapter':'osworld',
            'task_file':str(taskfile),'config_file':str(work/'evaluation-config.json'),
            'interaction_authorized':True,'intervention_scope':'main_workflow',
            'environment':environment(job,work/f'validation-cache-{i}')})
    save(work/'suite.json',suite)
    return suite


def evaluate_learning_lane(root,plan,manifest,arm,checkpoint,lane,learned,work):
    """One independent validation slot; another lane cannot occupy this slot."""
    from python.online_ablation import validate_active_mask
    from pending_evaluation import choose_evaluation_candidate,runtime_part
    check_stop(root)
    armroot=root/'arms'/arm;registry=str(armroot/'registry')
    current=cli(plan,'runtime-config','--registry',registry,'--mode','enforce')
    state=cli(plan,'status','--registry',registry)
    candidate=learned.get('candidate')
    if candidate:validate_active_mask(arm,candidate,read(armroot/'initial.json')['config'])
    selection=choose_evaluation_candidate(state,current['registry_version_id'],candidate,
        armroot/'updates',checkpoint['after_episode'],lane=lane)
    status={'lane':lane,'before_version':current['registry_version_id'],
            'evaluation_selection':{k:v for k,v in selection.items() if k!='candidate'}}
    selected=selection['candidate']
    if selected is None:
        status['evaluation']={'status':'no_eligible_candidate'}
        candidate_parent=state['versions'].get((candidate or {}).get('parent'),state['versions'][current['registry_version_id']])
        if candidate and runtime_part(candidate)==runtime_part(candidate_parent):
            status['evaluation']={'status':'hypotheses_only_no_runtime_change','candidate_id':candidate['id']}
        return status
    original_id=selected['id']
    try:
        if selection.get('requires_rebase'):
            selected=cli(plan,'rebase','--registry',registry,'--candidate',original_id,'--lane',lane)
            status['rebase']={'origin_candidate_id':original_id,'candidate_id':selected['id'],
                              'parent_id':selected['parent'],'requires_fresh_evaluation':True}
        validate_active_mask(arm,selected,read(armroot/'initial.json')['config'])
        suite=prepare_suite(root,plan,arm,checkpoint,current,selected,work,manifest)
        if suite is None:
            status['evaluation']={'status':'blocked_coverage','candidate_id':selected['id'],
                'retry_on_future_coverage':True,'reason':'Independent cumulative development pool lacks normal/failure exposure'}
        else:
            background={'schema_version':1,'registry':str(armroot/'registry'),'workspace':str(work/'evaluation'),
                'python':plan['python'],'node':plan['node'],'suite':str(work/'suite.json'),
                'budget_cny':100,'per_case_budget_cny':3,'max_jobs':100,'poll_seconds':5,
                'case_timeout_seconds':1200,'cost_ratio_limit':1.05,'allow_live':True}
            save(work/'background.json',background);check_stop(root)
            with (work/'evaluation.log').open('w') as log:
                subprocess.run([plan['node'],str(Path(__file__).with_name('evaluate.mjs')),str(work/'background.json'),
                    selected['id'],str(root)],env=env_settings(plan),stdout=log,stderr=subprocess.STDOUT,check=True)
            status['evaluation']=read(work/'evaluation-result.json')
            status['evaluation']['candidate_id']=selected['id']
            if status['evaluation']['status']=='blocked_coverage':
                status['evaluation']['retry_on_future_coverage']=True
    except Exception as error:
        check_stop(root)
        # Preserve every artifact and reservation. A failed validation does not
        # prevent the independent lane from being evaluated; never replay it here.
        status['evaluation']={'status':'failed','error_type':type(error).__name__,
            'reason':(getattr(error,'stderr',None) or str(error))[-6000:], 'candidate_id':selected['id']}
    status['evaluation']['origin_candidate_id']=original_id
    status['after_version']=cli(plan,'runtime-config','--registry',registry,'--mode','enforce')['registry_version_id']
    save(work/'lane-result.json',status)
    return status


def evolve(root,plan,manifest,arm,checkpoint,current,sources):
    from python.batch_learning import learn_batch_lanes
    from python.runtime import MeteredClient
    from python.online_ablation import validate_active_mask
    check_stop(root)
    armroot=root/'arms'/arm;work=armroot/'updates'/str(checkpoint['after_episode']);work.mkdir(parents=True)
    cfg=base_config(root,plan,arm,current['config'],f"{arm}-learn-{checkpoint['after_episode']}",True)
    cfg.update(batch_registry=str(armroot/'registry'))
    first=checkpoint['after_episode']-len(sources)+1
    status_file=armroot/'status.json'
    scored=read(status_file)['results'] if status_file.exists() else []
    history_files=[armroot/'episodes'/f"{row['index']:03d}"/'batch-source.json'
                   for row in scored if row['index']<first]
    learned=learn_batch_lanes(cfg,manifest,sources,work/'learning',
        lambda lane,config,directory:MeteredClient(config,directory),plan['node'],history_files,
        check_stop=lambda:check_stop(root))
    status={'before_version':current['registry_version_id'],'learning':learned,'evaluations':{},
            'independent_learning':True}
    # Both proposals already exist before either validation can change active.
    # Each has its own slot, meter, coverage gate and artifact directory.
    for lane in ('task','workflow'):
        check_stop(root)
        result=learned['lanes'][lane]
        if result['status']=='disabled':
            status['evaluations'][lane]={'evaluation':{'status':'disabled'}}
            continue
        lane_work=work/'evaluations'/lane;lane_work.mkdir(parents=True)
        try:
            status['evaluations'][lane]=evaluate_learning_lane(root,plan,manifest,arm,checkpoint,lane,result,lane_work)
        except Exception as error:
            check_stop(root)
            status['evaluations'][lane]={'evaluation':{'status':'failed','error_type':type(error).__name__,
                'reason':(getattr(error,'stderr',None) or str(error))[-6000:]}}
        save(work/'lane-progress.json',status)
    status['evaluation']={'status':'independent_lanes_completed',
        'lane_statuses':{k:v['evaluation']['status'] for k,v in status['evaluations'].items()}}
    after=cli(plan,'runtime-config','--registry',str(armroot/'registry'),'--mode','enforce')
    validate_active_mask(arm,after['config'],read(armroot/'initial.json')['config'])
    status.update(after_version=after['registry_version_id'],published=after['registry_version_id']!=current['registry_version_id'],
        workflow_changed=after['config'].get('workflow')!=current['config'].get('workflow'),
        task_experiences=sum(x.get('kind')=='task' for x in after['config']['experiences']),
        collaboration_experiences=sum(x.get('kind')=='collaboration' for x in after['config']['experiences']))
    save(work/'summary.json',status)
    return status


def run_arm(root,arm):
    plan,manifest=load_plan(root);check_stop(root)
    armroot=root/'arms'/arm
    if (armroot/'status.json').exists():raise ValueError('existing arm state; no implicit restart')
    sys.path[:0]=[str(Path(plan['assets'])/'deps'),plan['osworld']]
    state={'arm':arm,'status':'running','results':[],'updates':[]};sources=[]
    current=cli(plan,'runtime-config','--registry',str(armroot/'registry'),'--mode','enforce')
    checkpoints={c['after_episode']:c for c in manifest['checkpoints']}
    try:
        for index,job in enumerate(manifest['tasks'],1):
            out=armroot/'episodes'/f'{index:03d}'
            result=episode(root,plan,arm,job,current,out)
            state['results'].append({'index':index,'task_id':job['id'],'official_score':result['official_score'],
                'version':current['registry_version_id'],'policy_id':current['config']['version_id'],'result_file':str(out/'result.json')})
            save(armroot/'status.json',state)  # Score durably precedes all learning from this trajectory.
            sources.append(out/'batch-source.json')
            if index in checkpoints:
                state['updates'].append(evolve(root,plan,manifest,arm,checkpoints[index],current,sources))
                sources=[]
                current=cli(plan,'runtime-config','--registry',str(armroot/'registry'),'--mode','enforce')
                save(armroot/'status.json',state)
        state['status']='completed'
    except BaseException as error:
        state.update(status='stopped',error=str(error)[-1500:])
        save(root/'ERROR-STOP.json',{'arm':arm,'error':state['error'],'time':time.time()})
        raise
    finally:save(armroot/'status.json',state)


def execute(root):
    plan,manifest=load_plan(root);check_stop(root)
    # Explicit invocation is required; deployment and preflight never enable live calls.
    if (root/'launch.json').exists():raise ValueError('experiment already launched; no implicit restart')
    save(root/'launch.json',{'pid':os.getpid(),'started':time.time(),'mode':manifest['mode'],'workers':4})
    def launch(arm):
        with (root/'arms'/arm/'worker.log').open('w') as log:
            p=subprocess.run([plan['python'],str(Path(__file__).resolve()),'arm',str(root),arm],
                env=env_settings(plan),stdout=log,stderr=subprocess.STDOUT)
        if p.returncode:save(root/'ERROR-STOP.json',{'arm':arm,'exit_code':p.returncode})
        return {'arm':arm,'exit_code':p.returncode}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(launch,ARMS))
    save(root/'completion.json',{'results':results,'budget':remaining(plan['shared_budget']['path'])})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=['preflight','execute','arm','worker']);parser.add_argument('arguments',nargs='*')
    args=parser.parse_args()
    if args.mode=='worker':worker(*args.arguments)
    elif args.mode=='arm':run_arm(Path(args.arguments[0]).resolve(),args.arguments[1])
    elif args.mode=='execute':execute(Path(args.arguments[0]).resolve())
    else:
        root=Path(args.arguments[0]).resolve();plan,manifest=load_plan(root)
        for arm in ARMS:
            state=cli(plan,'runtime-config','--registry',str(root/'arms'/arm/'registry'),'--mode','enforce')
            cfg=base_config(root,plan,arm,state['config'],'preflight',False)
            assert cfg['allow_live'] is False and cfg['collaboration_learning']['enabled'] is False
        print(json.dumps({'status':'preflight_passed','arms':4,'scored_episodes':400,'api_calls':0,
            'learning':'batch boundaries enabled on explicit launch','budget':remaining(plan['shared_budget']['path'])}))
