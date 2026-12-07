"""Finite training -> batch proposal -> native regression -> heldout release pipeline."""
from pathlib import Path
import hashlib,io,json,os,sqlite3,subprocess,sys,time,traceback
from batch_recovery import review_closed_reservations,validate_resume_source
from evaluation_plan import build_evaluation_plan,inspect_native_coverage
R=Path(__file__).resolve().parent
B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
NODE=str(B/'.venv/bin/node')

def save(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def cli(*args):return json.loads(subprocess.check_output([NODE,str(R/'runtime-r2/cli.mjs'),*args],text=True))
def accounting():
    if not (R/'budget.sqlite').exists():return []
    with sqlite3.connect('file:'+str(R/'budget.sqlite')+'?mode=ro',uri=True) as db:
        return [dict(status=s,calls=n,cny=c) for s,n,c in db.execute('select status,count(*),sum(charge) from calls group by status')]
def check_continue():
    if (R/'USER-STOP.json').exists():raise RuntimeError('user stop')
    review_closed_reservations(R)

def initialize_controls(root):
    for kind in ('transport','controller'):
        directory=Path(root)/'control'/kind;directory.mkdir(parents=True,exist_ok=True)
        for name,value in [('settings.json',{'max_inflight':1}),('health.json',{'consecutive_failures':0,'retry_at':0})]:
            path=directory/name
            if not path.exists():
                with path.open('x') as stream:json.dump(value,stream)
        assert json.loads((directory/'settings.json').read_bytes())=={'max_inflight':1},'unexpected concurrency setting'
        assert isinstance(json.loads((directory/'health.json').read_bytes()),dict)
        (directory/'slot-0.lock').touch(exist_ok=True)

def main(resume=False):
    assert str(R)=='/data/share/lizh639/jz-live-validation-20261104/fast-batch-20261105'
    auth=json.loads((R/'authorization.json').read_bytes());limit=auth['budget_cny']
    assert auth['status']=='approved' and type(limit) in (int,float) and limit>0
    previous=json.loads((R/'live-status.json').read_bytes()) if resume else None
    if resume:
        assert previous['status']=='stopped' and len(previous['results'])==8 and not (R/'batch-learning-r2').exists(),'Only completed eight-task batch may restart learning'
        assert not (R/'USER-STOP.json').exists(),'User stop retained'
    else:assert not (R/'live-status.json').exists(),'No automatic rerun or reset'
    initialize_controls(R)
    sys.path[:0]=[str(R/'runtime-r2/yz_source'),str(B/'OSWorld')]
    from python.suz_agent import SUZAgent
    from python.run_osworld import run_task
    from python.runtime import MeteredClient
    from python.batch_learning import learn_batch
    from python.collaboration_learning import _bytes
    from python.main_workflow_trace import freeze_main_trace
    from desktop_env.desktop_env import DesktopEnv
    from PIL import Image
    state={'status':'preflight','budget_limit_cny':limit,'results':previous['results'] if previous else [],
           'started':previous['started'] if previous else time.time()}
    if resume:state['resumed_at']=time.time()
    save(R/'live-status-r2.json',state)
    try:
        lock=cli('lock');assert lock['sha256']==json.loads((R/'source-lock-r2.json').read_bytes())['sha256']
        manifest=json.loads((R/'manifest.json').read_bytes())
        tasks={}
        for row in manifest['tasks']:
            raw=(B/'OSWorld/evaluation_examples/examples'/row['domain']/(row['id']+'.json')).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==row['task_sha256'],'benchmark task changed'
            task=json.loads(raw);assert task['instruction']==row['instruction']
            tasks[row['id']]=task
        cli('init','--registry',str(R/'registry-r2'),'--main-workflow','yes')
        baseline=cli('runtime-config','--registry',str(R/'registry-r2'),'--mode','enforce')
        cfg=json.loads((R.parent/'task-1/config.json').read_bytes())
        for key in ('provider_key_file','api_key','collaboration_evolution','collaboration_registry','collaboration_learning'):
            cfg.pop(key,None)
        cfg.update(json.loads((R/'low-effort-profile.json').read_bytes())['runtime_overrides'])
        cfg.update(allow_live=True,mode='suz',structured_context=True,api_key_env='SUZ_API_KEY',
            monetary_limits_disabled=False,budget_cny=min(limit,2),transport_recoveries=0,
            provider_hold_file=str(R/'provider-hold.json'),transport_gate_directory=str(R/'control/transport'),
            controller_gate_directory=str(R/'control/controller'),collaboration_evolution=baseline['config'],
            collaboration_source_sha256=lock['sha256'],
            shared_budget={'path':str(R/'budget.sqlite'),'bucket':'batch','total_limit_cny':limit,'bucket_limit_cny':limit})
        save(R/'model-config-r2.json',cfg)

        def episode(row,label,version=None):
            check_continue();out=R/label;out.mkdir();config=json.loads(json.dumps(cfg));config['task_id']=row['id']
            if version:config['collaboration_evolution']=version['config']
            save(out/'config.json',config);save(out/'task.json',tasks[row['id']])
            state.update(status=label,current_task=row['id'],accounting=accounting());save(R/'live-status-r2.json',state)
            agent=None;env=None
            try:
                env=DesktopEnv(provider_name='docker',path_to_vm=str(B/'vm/Ubuntu.qcow2'),action_space='pyautogui',
                    cache_dir=str(out/'cache'),headless=True,screen_size=(1920,1080),require_a11y_tree=False,
                    require_terminal=False,recording_update='off')
                env.provider.container.rename('jz-batch-'+str(os.getpid())+'-'+label)
                save(out/'container.json',{'id':env.provider.container.id,'name':env.provider.container.name})
                for attempt in range(45):
                    pixels=list(Image.open(io.BytesIO(env.controller.get_screenshot())).convert('RGB').resize((80,45)).getdata())
                    if attempt>=4 and sum(max(p)<16 for p in pixels)/len(pixels)<.95 and len(set(pixels))>64:break
                    time.sleep(2)
                else:raise TimeoutError('desktop unavailable')
                agent=SUZAgent(config,out,node=NODE)
                result=run_task(agent,env,tasks[row['id']],out)
                state['results'].append({'label':label,**result})
            finally:
                if agent is not None:agent.close()
                if env is not None:env.close()
                state['accounting']=accounting();save(R/'live-status-r2.json',state)
            if result.get('error') and result.get('model_requests',0)==0:
                raise RuntimeError('pre-model engineering failure; stop batch: '+result['error'])
            for trace in sorted((out/'main-workflow-traces').glob('F*')):
                try:freeze_main_trace(out,trace.name,out/('frozen-'+trace.name))
                except ValueError:pass
            return out

        training=[row for row in manifest['tasks'] if row['split']=='train']
        training.sort(key=lambda row:({'os':0,'chrome':1,'vlc':2}[row['domain']],row['id']))
        sources=[];reused={}
        assert all((R/('train-'+str(i))/'batch-source.json').is_file() for i in range(1,9))
        for index,row in enumerate(training):
            label='train-'+str(index+1)
            if resume and (R/label).exists():
                source,proof=validate_resume_source(R,label,tasks[row['id']],json.loads((R/'source-lock.json').read_bytes())['sha256'],baseline['config'])
                assert any(r['label']==label and r['task_id']==row['id'] for r in state['results']),'saved result missing from prior checkpoint'
                sources.append(source);reused[label]=proof;save(R/'reused-sources-r2.json',reused)
                continue
            out=episode(row,label)
            if (out/'controller.json').exists():
                snapshot=json.loads((out/'controller.json').read_bytes());file=out/'batch-source.json'
                file.write_bytes(_bytes(snapshot));sources.append(file)
        check_continue();state['status']='batch_learning';save(R/'live-status-r2.json',state)
        learning=dict(cfg,batch_registry=str(R/'registry-r2'),task_id='batch-learning-r2',max_requests=2,max_seconds=900,
                      initial_output_tokens=32768,max_output_tokens=32768,budget_cny=min(limit,2))
        learner=MeteredClient(learning,R/'learning-meter-r2')
        result=learn_batch(learning,manifest,sources,R/'batch-learning-r2',learner,NODE)
        state['learning']=result;save(R/'live-status-r2.json',state)
        if result['status']!='candidate_recorded' or result['candidate'].get('unchanged'):
            state['status']='finished_no_candidate';return
        candidate=result['candidate']
        registry_state=cli('status','--registry',str(R/'registry-r2'))
        plan=build_evaluation_plan(registry_state['versions'][candidate['parent']],candidate)
        save(R/'evaluation-plan-r2.json',plan);state['candidate_changes']=plan
        if not plan['runtime_changed']:
            state['status']='finished_no_runtime_change';return
        validation=[row for row in manifest['tasks'] if row['split']=='validation']
        # Collect genuine normal/failure boundaries with the same low-effort runtime.
        # Validation trajectories stay outside the learning registry and model input.
        local=[];kinds=set()
        for index,row in enumerate(validation):
            out=episode(row,'validation-source-r2-'+str(index+1))
            for frozen in sorted(out.glob('frozen-F*')):
                initial=json.loads((frozen/'controller.json').read_bytes())
                prefix=json.loads((frozen/'main-prefix.json').read_bytes())
                status=json.loads((frozen/'trace-status.json').read_bytes())
                if status.get('boundary')!='waiting_observation' or not initial.get('recent'):continue
                eid=initial['recent'][-1];expected=None
                for item in prefix:
                    if item['role']!='monitor':continue
                    try:
                        from python.runtime import parse_json
                        verdict=parse_json(item['output']).get('latest_action',{})
                        if verdict.get('evidence_id')==eid:expected=verdict.get('outcome')
                    except (ValueError,TypeError):pass
                if expected not in ('effective','ineffective'):continue
                kind='normal' if expected=='effective' else 'failure'
                # At most two naturally occurring cases per category, fixed before candidate execution.
                if sum(c['kind']==kind for c in local)>=2:continue
                local.append({'case_id':f"{row['domain']}-{index}-{frozen.name}",'task_id':row['id'],'kind':kind,
                    'role':'main_workflow','intervention_scope':'main_workflow','fixture_dir':str(frozen),
                    'expect':{'checks':[{'path':f"state.feedback.{len(initial['feedback'])}.latest_action.outcome",'equals':expected},
                        {'path':f"state.feedback.{len(initial['feedback'])}.latest_action.evidence_id",'equals':eid},
                        {'path':'state.mainWorkflowExecution.status','equals':'waiting_observation'}]}})
                kinds.add(kind)
            if kinds=={'normal','failure'}:break
        if kinds!={'normal','failure'}:
            save(R/'local-coverage-r2.json',{'status':'blocked_coverage','cases':local,'reason':'no natural normal/failure pair in bounded heldout collection'})
            state['status']='blocked_local_coverage';return
        suite={'schema_version':1,'local_cases':local,'task_cases':[]}
        for index,row in enumerate(validation):
            file=R/('heldout-'+str(index)+'.json');save(file,tasks[row['id']])
            suite['task_cases'].append({'case_id':'heldout-'+str(index),'task_id':row['id'],'adapter':'osworld',
                'task_file':str(file),'config_file':str(R/'model-config-r2.json'),'interaction_authorized':True,
                'intervention_scope':'main_workflow','environment':{'provider_name':'docker','path_to_vm':str(B/'vm/Ubuntu.qcow2'),
                    'cache_dir':str(R/'eval-cache'),'headless':True,'screen_size':[1920,1080],'recording_update':'off'}})
        save(R/'suite-r2.json',suite)
        save(R/'background-r2.json',{'schema_version':1,'registry':str(R/'registry-r2'),'workspace':str(R/'evaluation-r2'),
            'python':str(B/'.venv/bin/python'),'node':NODE,'suite':str(R/'suite-r2.json'),'budget_cny':limit,
            'per_case_budget_cny':min(limit,2),'max_jobs':1,'poll_seconds':5,'case_timeout_seconds':1200,
            'cost_ratio_limit':1.05,'allow_live':True})
        check_continue();state['status']='evaluating';save(R/'live-status-r2.json',state)
        subprocess.run([NODE,str(R/'evaluate_batch_r2.mjs'),candidate['id']],check=True)
        evaluation=json.loads((R/'evaluation-result-r2.json').read_bytes());state['evaluation']=evaluation
        diagnostics=[]
        for coverage in (R/'evaluation-r2').rglob('coverage.json'):
            diagnostics.append(inspect_native_coverage(plan,coverage))
        save(R/'coverage-diagnostics-r2.json',diagnostics)
        if evaluation['status']=='promoted':
            active=cli('runtime-config','--registry',str(R/'registry-r2'),'--mode','enforce')
            assert active['registry_version_id']==candidate['id']
            # Explicit later task loads the newly active version. This is an inheritance
            # smoke on an existing heldout task, not an extra generalization score.
            out=episode(validation[-1],'inheritance-r2',active)
            snapshot=json.loads((out/'controller.json').read_bytes())
            assert snapshot['collaborationEvolution']['version_id']==active['config']['version_id']
            save(R/'inheritance-r2.json',{'version_id':active['registry_version_id'],'config_id':active['config']['version_id'],
                'loaded':True,'new_generalization_evidence':False})
        state['status']='finished_'+evaluation['status']
    except BaseException as error:
        state.update(status='stopped',error_type=type(error).__name__,error=str(error)[:1200]);traceback.print_exc()
    finally:
        state.update(accounting=accounting(),finished=time.time());save(R/'live-status-r2.json',state)
    print(json.dumps(state,ensure_ascii=False))

if __name__=='__main__':
    if sys.argv[1:] not in ([],['--resume-learning']):raise SystemExit('Usage: run_batch.py [--resume-learning]')
    main(resume=sys.argv[1:]==['--resume-learning'])
