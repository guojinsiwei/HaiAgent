"""One real frozen baseline through the zero-call sampling implementation."""
from pathlib import Path
import json,sys
from baseline_sampling import sample_baseline
R=Path(__file__).resolve().parent;B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
sys.path.insert(0,str(R/'runtime-r2/yz_source'))
registry=json.loads((R/'registry-r2/experience-store.json').read_bytes());v=registry['versions'][registry['active']]
version={k:v[k] for k in ('id','policy_id','experiences','workflow','execution_policy') if k in v}
for fixture in sorted((R/'validation-source-r2-1').glob('frozen-F*')):
    state=json.loads((fixture/'controller.json').read_bytes());trace=json.loads((fixture/'trace-status.json').read_bytes())
    if not state.get('recent') or trace['boundary']!='waiting_observation':continue
    case={'case_id':'sampling-proof','task_id':state['taskId'],'kind':'normal','role':'main_workflow',
        'intervention_scope':'main_workflow','fixture_dir':str(fixture),
        'expect':{'checks':[{'path':'state.mainWorkflowExecution.status','equals':'waiting_observation'}]}}
    request={'schema_version':1,'case':case,'task_level':False,'arm':'baseline','version':version,
        'runtime_sha256':registry['runtime_sha256'],'output_dir':str(R/'sampling-proof-r2'),'budget_cny':1,
        'allow_live':True,'node':str(B/'.venv/bin/node'),'base_dir':str(R)}
    result=sample_baseline(request,R/'sampling-proof-r2')
    print(json.dumps({k:v for k,v in result.items() if k!='accepted_feedback'}));break
else:raise RuntimeError('No complete frozen validation boundary yet')
