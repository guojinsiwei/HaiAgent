"""Synthetic injection plumbing smoke: real JZ modules, no API or GUI.

The scripted learner returns a hand-authored graph according to an injected
lesson. This tests runtime wiring, not autonomous model invention or real gain.
Synthetic quarantine is retained and production publication must be rejected.
"""
from pathlib import Path
import argparse,copy,hashlib,json,os,subprocess,sys,types
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
JZ=HERE.parent/'JZ'
sys.path[:0]=[str(JZ/'yz_source'),str(JZ/'yz_source/tests'),
    str(HERE.parent/'KM-critic-evidence-repair-20261029/.test-deps')]
if os.name=='nt':
    shim=types.ModuleType('fcntl');shim.LOCK_EX=2;shim.LOCK_NB=4;shim.LOCK_UN=8
    def forbidden(*args,**kwargs):raise AssertionError('Live Linux accounting cannot run in this Windows synthetic smoke')
    shim.flock=forbidden;sys.modules['fcntl']=shim

from python.batch_learning import learn_batch
from python.collaboration_learning import _bytes
from python.suz_agent import SUZAgent
from python.runtime import MeteredClient
from test_runtime import configuration
from test_hld_critic import HldScript
from test_five_roles import screenshot

def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def command(*args,check=True):
    result=subprocess.run(['node',str(JZ/'cli.mjs'),*args],capture_output=True,text=True,encoding='utf-8')
    if check and result.returncode:raise RuntimeError(result.stderr)
    return json.loads(result.stdout) if result.returncode==0 else {'exit_code':result.returncode,'error':result.stderr.strip()}

def main(output):
    os.chdir(JZ/'yz_source')
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False)
    before=command('lock');write(output/'source-before.json',before)
    registry=output/'isolated-registry'
    command('init','--registry',str(registry),'--main-workflow','yes')
    initial=command('runtime-config','--registry',str(registry),'--mode','enforce')
    parent=initial['config'];write(output/'parent-graph.json',parent['workflow'])
    lesson={
        'kind':'collaboration',
        'condition':'Synthetic smoke only: periodic Monitor appears redundant when Converter succeeds and final Critic still verifies the result.',
        'avoid_when':'Do not generalize outside this scripted fixture; retain all native goal, evidence, action, budget and verification gates.',
        'lesson':'Test the wiring hypothesis by making the periodic Monitor branch depend on Converter failure. Keep the existing final verification path unchanged.',
        'roles':{'planner':'Retain the native plan and route obligations.',
                 'solver':'Use the native Solver and action admission paths.',
                 'monitor':'Run the optional periodic check only when Converter failed in this fixture.'},
        'signals':['synthetic periodic monitor redundancy']}
    write(output/'injected-experience.json',{'provenance':'hand_authored_synthetic','experience':lesson})
    manifest={'tasks':[],'evolution_plan':{'min_distinct_training_tasks':8,'min_domains':3}}
    sources=[]
    for i in range(8):
        task_id='synthetic-injection-train-'+str(i+1)
        manifest['tasks'].append({'id':task_id,'split':'train','domain':['editor','mail','browser'][i%3]})
        snap={'taskId':task_id,'instruction':'Synthetic monitor coordination fixture',
            'step':1,'halted':'synthetic_fixture_complete','collaborationEvolution':parent,
            'events':[{'type':'role_applied','role':'planner','step':0},
                {'type':'main_workflow_step','step':0,'synthetic':True,'hand_authored_lesson':lesson},
                {'type':'halt','reason':'synthetic_fixture_complete','step':1}], 'evidence':{}}
        source=output/'sources'/(task_id+'.json');source.parent.mkdir(exist_ok=True);source.write_bytes(_bytes(snap));sources.append(source)
    write(output/'manifest.json',manifest)
    class ScriptedLearner:
        testing=True
        calls=0
        def complete(self,role,payload):
            self.calls+=1
            data=json.loads(payload['messages'][1]['content']);rows=[data,*data['batch_trajectories']]
            assert len(rows)==8
            assert all(any(event['value'].get('hand_authored_lesson')==lesson for event in row['events']) for row in rows)
            graph=copy.deepcopy(data['existing_workflow'])
            monitor=next(node for node in graph['nodes'] if node.get('condition')=={'kind':'scheduled','role':'monitor'})
            old=copy.deepcopy(monitor['condition']);monitor['condition']={'kind':'role_failed','role':'converter'}
            citations=[{'task_id':row['task']['taskId'],'snapshot_sha256':row['source_sha256'],
                'event_indices':[0,1],'evidence_ids':[],'outcome':'unknown'} for row in rows[:2]]
            write(output/'graph-change.json',{'provenance':'scripted_test_learner_not_model_invention',
                'node':monitor['id'],'before':old,'after':monitor['condition']})
            response={'experiences':[{**lesson,'sources':citations}],'retire_ids':[],
                'reason':'Scripted synthetic injection tests one hand-authored scheduling hypothesis; no measured gain is claimed.',
                'workflow':graph,'workflow_sources':citations}
            return json.dumps(response)
    learner=ScriptedLearner()
    with patch('urllib.request.urlopen',side_effect=AssertionError('Real model/network forbidden')):
        learned=learn_batch({'batch_registry':str(registry),'role_model':'scripted-offline',
            'max_output_tokens':32768},manifest,sources,output/'learning',learner)
    assert learned['status']=='candidate_recorded' and learner.calls==1
    candidate=learned['candidate'];assert candidate['quarantined'] is True
    write(output/'candidate-graph.json',candidate['workflow'])
    write(output/'candidate.json',candidate)
    cfg=configuration();cfg.update(structured_context=True,hld_critic=True,active_verification=True,
        adaptive_recovery=True,semantic_completion_audit=True,route_feedback=True,monitor_every=1,
        route_window=99,allow_live=False)
    write(output/'base-config.json',cfg)
    prepared=output/'candidate-evaluation-config.json'
    command('prepare','--registry',str(registry),'--base-config',str(output/'base-config.json'),
        '--out',str(prepared),'--mode','enforce','--version',candidate['id'],'--evaluation','yes')
    candidate_cfg=json.loads(prepared.read_bytes())
    assert candidate_cfg['collaboration_evolution']['version_id']==candidate['policy_id']

    def episode(task_id,arm,config,mismatch=False):
        folder=output/'native-runs'/(task_id+'-'+arm);folder.mkdir(parents=True)
        configuration=copy.deepcopy(config);configuration['task_id']=task_id
        configuration['collaboration_source_sha256']=before['sha256']
        script=HldScript(mismatch=mismatch);meter=MeteredClient(configuration,folder,sender=script)
        agent=SUZAgent(configuration,folder,client=meter)
        for name in ('_hld_prediction','_hld_prediction_cycle','_adaptive_prediction','_active_prediction',
                     '_review_active_completion','_review_shared_checks','_hld_review'):
            def fail_legacy(*args,_name=name,**kwargs):raise AssertionError('legacy orchestration used: '+_name)
            setattr(agent,name,fail_legacy)
        outputs=[]
        try:
            for index in range(2):
                with patch('urllib.request.urlopen',side_effect=AssertionError('Real API forbidden')):
                    result=agent.predict('inspect desktop',{'screenshot':screenshot(index)})
                outputs.append(result[1])
                agent.record_feedback('unknown','Synthetic screenshot fixture; no GUI action was executed')
            state=agent.bridge.call('snapshot')
            write(folder/'final-controller.json',state)
            operations=[{k:row[k] for k in ('operation_type','role','stage') if k in row}
                for row in state['events'] if row.get('type')=='main_workflow_operation']
            result={'task_id':task_id,'arm':arm,'scripted_model':True,'external_api_calls':0,'gui_actions':0,
                'loaded_config_id':state['collaborationEvolution']['version_id'],
                'actions_proposed_only':outputs,'halted':state.get('halted'),
                'role_calls':[{'role':row['role'],'stage':(row.get('context') or {}).get('stage')} for row in script.calls],
                'operations':operations,'monitor_calls':sum(row['role']=='monitor' for row in script.calls),
                'scripted_responses':len(script.calls),'native_accepted_completion':state.get('halted')=='visually_accepted'}
            write(folder/'summary.json',result)
            return result
        finally:agent.close()

    baseline_cfg={**copy.deepcopy(cfg),'collaboration_evolution':parent}
    results=[]
    for task,mismatch in [('normal',False),('false-completion',True)]:
        a=episode('synthetic-'+task,'baseline',baseline_cfg,mismatch)
        b=episode('synthetic-'+task,'candidate',candidate_cfg,mismatch)
        assert a['monitor_calls']>b['monitor_calls']
        assert a['operations']!=b['operations']
        if mismatch:assert not a['native_accepted_completion'] and not b['native_accepted_completion']
        else:assert a['native_accepted_completion'] and b['native_accepted_completion']
        results.append({'case':task,'baseline':a,'candidate':b})
    # Explicit evaluation pin on another independent test task; no active release.
    later=episode('synthetic-later-task','candidate',candidate_cfg)
    assert later['loaded_config_id']==candidate['policy_id'] and later['native_accepted_completion']
    report_path=output/'synthetic-publication-check.json'
    write(report_path,{'schema_version':1,'provenance':'synthetic','candidate_id':candidate['id'],
        'parent_id':candidate['parent'],'reason':'Check synthetic publication is blocked; no fabricated production evidence.'})
    rejected=command('evaluate','--registry',str(registry),'--report',str(report_path))
    assert rejected['eligible'] is False and any('quarantined' in reason for reason in rejected['reasons'])
    promotion=command('promote','--registry',str(registry),'--report-id',rejected['id'],check=False)
    assert promotion.get('exit_code') and 'quarantined' in promotion['error']
    active=command('runtime-config','--registry',str(registry),'--mode','enforce')
    after=command('lock');assert before==after and active==initial
    write(output/'source-after.json',after)
    summary={'status':'passed','runtime_sha256':after['sha256'],'source_unchanged':True,
        'external_api_calls':0,'gui_actions':0,'learning':'scripted_test_learner_not_autonomous_model_generation',
        'synthetic_training_tasks':8,'candidate_id':candidate['id'],'candidate_quarantined':True,
        'native_graph_operation_difference':True,'normal_completion_preserved':True,'false_completion_rejected':True,
        'later_task_explicit_candidate_load':True,'automatic_publication':'correctly_blocked_synthetic_candidate',
        'active_registry_version_unchanged':active['registry_version_id']==initial['registry_version_id'],
        'production_registry_accessed':False,'real_performance_gain_measured':False,
        'comparisons':results,'later_task':later,'publication_gate':rejected,'promotion_rejection':promotion}
    write(output/'RESULT.json',summary)
    print(json.dumps({k:v for k,v in summary.items() if k not in ('comparisons','later_task','promotion_rejection')},ensure_ascii=False))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',default=str(HERE/'run-1'))
    main(parser.parse_args().output)
