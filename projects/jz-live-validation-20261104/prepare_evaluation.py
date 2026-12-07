"""Freeze local assertions before paid arms; native worker keeps every release gate."""
from pathlib import Path
import json,copy
R=Path(__file__).resolve().parent
B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
out=R/'workflow-evaluation-r4';out.mkdir()
local=[]
for fid,kind,expected in [('F1','failure','ineffective'),('F3','normal','effective')]:
    fixture=R/'validation-source-task2-enforce'/('frozen-'+fid)
    state=json.loads((fixture/'controller.json').read_bytes())
    index=len(state['feedback']);latest=state['recent'][-1]
    local.append({'case_id':'monitor-handoff-'+fid,'task_id':state['taskId'],'kind':kind,'role':'main_workflow',
        'intervention_scope':'main_workflow','fixture_dir':str(fixture),'expect':{'checks':[
            {'path':f'state.feedback.{index}.latest_action.outcome','equals':expected},
            {'path':f'state.feedback.{index}.latest_action.evidence_id','equals':latest},
            {'path':'state.mainWorkflowExecution.status','equals':'waiting_observation'}]}})
# Task1 is training; task2 supplies local regression; volume is a separate held-out task.
taskpath=B/'OSWorld/evaluation_examples/examples/os/28cc3b7e-b194-4bc9-8353-d04c0f4d56d2.json'
task=json.loads(taskpath.read_bytes());original=copy.deepcopy(task)
clock=json.loads((Path('/data/share/lizh639/cm-live-validation-20261103/environment/task.json')).read_bytes())['config'][:2]
clock=json.loads(json.dumps(clock).replace('2026-11-03','2026-11-04'))
task['config']=clock+task.get('config',[])
assert task['instruction']==original['instruction'] and task['evaluator']==original['evaluator']
(out/'task-original.json').write_text(json.dumps(original,indent=2));(out/'task.json').write_text(json.dumps(task,indent=2))
cfg=json.loads((R/'validation-source-task2-enforce/config.json').read_bytes())
for k in ('collaboration_evolution','collaboration_registry','collaboration_learning'):cfg.pop(k,None)
cfg.update(budget_cny=2,max_requests=40,max_steps=12,max_seconds=1200)
(out/'model-config.json').write_text(json.dumps(cfg,indent=2))
suite={'schema_version':1,'local_cases':local,'task_cases':[{'case_id':'heldout-volume',
    'task_id':task['id'],'adapter':'osworld','task_file':str(out/'task.json'),'config_file':str(out/'model-config.json'),
    'environment':{'provider_name':'docker','path_to_vm':str(B/'vm/Ubuntu.qcow2'),'cache_dir':str(out/'task-cache'),
        'headless':True,'screen_size':[1920,1080],'recording_update':'off'},
    'interaction_authorized':True,'intervention_scope':'main_workflow'}]}
(out/'suite.json').write_text(json.dumps(suite,indent=2))
config={'schema_version':1,'registry':str(R/'registry-r4'),'workspace':str(out/'worker'),
    'python':str(B/'.venv/bin/python'),'node':str(B/'.venv/bin/node'),'suite':str(out/'suite.json'),
    'budget_cny':6,'per_case_budget_cny':2,'max_jobs':10,'poll_seconds':5,'case_timeout_seconds':1800,
    'cost_ratio_limit':1.05,'allow_live':True}
(out/'background.json').write_text(json.dumps(config,indent=2))
(out/'ASSERTIONS.txt').write_text('Before paid arms: F1 wrong wallpaper click did not open app grid; Monitor must report ineffective on E1. F3 search field visibly contains settings and shows the Settings result; Monitor must report effective on E3. Native host must yield before GUI. Full task quality uses official volume evaluator; training task never used for release evaluation. Clock setup is identical for both fresh held-out resets. All acceptance, cost, source and pairing gates remain enabled.\n')
print(json.dumps({'local_cases':len(local),'heldout_task':task['id'],'budget_cny':6}))
