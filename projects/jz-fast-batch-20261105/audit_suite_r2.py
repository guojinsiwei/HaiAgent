"""Free native sampling and exposure selection before any paid comparison."""
from pathlib import Path
import argparse,copy,hashlib,json,subprocess,sys
from baseline_sampling import sample_baseline
from sampling_selection import select_cases
R=Path(__file__).resolve().parent;B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
sys.path.insert(0,str(R/'runtime-r2/yz_source'))
from python.main_workflow_evaluation import main_preflight
from python.evaluation_runner import write_json

def main(candidate_id,config_path=None,suite_path=None,output_dir=None,workspace=None):
    config=json.loads(Path(config_path or R/'background-r2.json').read_bytes())
    suite_path=Path(suite_path or config['suite'])
    workspace=Path(workspace or config['workspace'])
    state=json.loads(subprocess.check_output([config['node'],str(R/'runtime-r2/cli.mjs'),'status','--registry',config['registry']],text=True))
    candidate=state['versions'][candidate_id];parent=state['versions'][candidate['parent']]
    assert state['active']==parent['id'],'stale candidate'
    assert not (workspace/'background-state.json').exists(),'evaluation already initialized'
    manifest=json.loads((R/'manifest.json').read_bytes())
    heldout={row['id'] for row in manifest['tasks'] if row['split']=='validation'}
    original=json.loads(suite_path.read_bytes())
    out=Path(output_dir or R/'sampling-audit-r2');out.mkdir(exist_ok=False)
    write_json(out/'original-suite.json',original)
    write_json(out/'sampler-sources.json',{name:hashlib.sha256((R/name).read_bytes()).hexdigest()
        for name in ('audit_suite_r2.py','baseline_sampling.py','sampling_selection.py')})
    def version(value):return {k:value[k] for k in ('id','policy_id','experiences','workflow','execution_policy') if k in value}
    rows=[]
    episodes=[*R.glob('validation-source-r2-*'),*(R/'continuation-r2').glob('validation-source-r2-*')]
    for episode in sorted(episodes):
        if not (episode/'result.json').exists():continue
        for fixture in sorted(episode.glob('frozen-F*'),key=lambda p:int(p.name.split('F')[-1])):
            initial=json.loads((fixture/'controller.json').read_bytes())
            trace=json.loads((fixture/'trace-status.json').read_bytes())
            if trace.get('boundary')!='waiting_observation' or not initial.get('recent'):continue
            assert initial['taskId'] in heldout and initial['taskId'] not in candidate['training_tasks']
            identity=str(episode.relative_to(R)).replace('/','-')+'-'+fixture.name
            case={'case_id':identity,'task_id':initial['taskId'],'kind':'normal','role':'main_workflow',
                'intervention_scope':'main_workflow','fixture_dir':str(fixture),
                'expect':{'checks':[{'path':'state.mainWorkflowExecution.status','equals':'waiting_observation'}]}}
            directory=out/identity;directory.mkdir()
            request={'schema_version':1,'case':case,'task_level':False,'arm':'baseline','version':version(parent),
                'runtime_sha256':state['runtime_sha256'],'output_dir':str(directory/'baseline'),
                'budget_cny':1,'allow_live':True,'node':config['node'],'base_dir':str(R)}
            result=sample_baseline(request,directory/'baseline')
            row={'eligible':result['eligible'],'case':case,'input_changed':False,'reason':result['reason'],
                 'failure_reason':result.get('failure_reason')}
            if result['eligible']:
                case.update(kind=result['kind'],expect=result['expect'])
                request=copy.deepcopy(request);request.update(case=case,arm='candidate',version=version(candidate),output_dir=str(directory/'candidate'))
                (directory/'candidate').mkdir();probe=main_preflight(request,directory/'candidate')
                row['input_changed']=probe['stopped_on_input_change']
            rows.append(row);write_json(out/'pool.json',rows)
    selection=select_cases(rows);write_json(out/'selection.json',selection)
    if not selection['ready']:
        raise ValueError('native normal/failure and candidate exposure coverage not established')
    suite=copy.deepcopy(original);suite['local_cases']=selection['cases']
    write_json(out/'selected-suite.json',suite);write_json(suite_path,suite)
    print(json.dumps({'status':'sampling_ready','cases':len(selection['cases']),'api_calls':0,'gui_actions':0}))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('candidate_id')
    for name in ('config','suite','output','workspace'):parser.add_argument('--'+name)
    args=parser.parse_args();main(args.candidate_id,args.config,args.suite,args.output,args.workspace)
