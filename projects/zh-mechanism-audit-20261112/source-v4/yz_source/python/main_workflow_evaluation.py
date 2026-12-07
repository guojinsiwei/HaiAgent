"""Frozen full-workflow prefix evaluation. No environment or observe operation.

The native host may propose one GUI batch; execution stops before env.step.
Free probes replay only exactly matched archived model requests. At the first
new input they stop, never assigning an old response to a changed request.
"""
import copy
import json
import subprocess
from pathlib import Path
from .evaluation_runner import (copy_frozen_fixture,prepare_config,FrozenBridge,write_json,
                                encoded,digest,check_expectations,resolved)

class PrefixDivergence(BaseException):pass

def validate_paid_main_request(request):
    """Require worker's pinned free probe before any live main-workflow arm."""
    descriptor=request.get('main_coverage');parent=request.get('parent_version')
    if not isinstance(descriptor,dict) or set(descriptor)!={'path','sha256'} or not Path(descriptor['path']).is_absolute() or not isinstance(parent,dict):
        raise ValueError('live main evaluation requires pinned worker coverage and parent version')
    data=Path(descriptor['path']).read_bytes()
    if digest(data)!=descriptor['sha256']:raise ValueError('main behavior coverage changed')
    coverage=json.loads(data)
    version=request['version']
    if request['arm']=='baseline' and version!=parent:raise ValueError('baseline arm is not the pinned parent')
    from .evaluation_runner import ROOT
    code="""import fs from 'node:fs';
import {validateMainCoverage} from './lib/main-coverage-proof.mjs';
import {coverageDigest} from './lib/coverage.mjs';
import {enforceWorkflowUpdate} from './lib/workflow-update.mjs';
const q=JSON.parse(fs.readFileSync(process.argv[1]));
if(coverageDigest(q.version)!==q.coverage[q.arm+'_sha256'])throw Error('main coverage arm version mismatch');
enforceWorkflowUpdate(q.baseline.workflow,q.candidate.workflow);
validateMainCoverage(q);
console.log(JSON.stringify({verified:true}));"""
    check_file=Path(request['output_dir'])/'behavior-proof-request.json'
    # Read the immutable candidate version from its recorded free-probe request.
    first=coverage['cases'][0];record=first['candidate']['preflight']['preflight-request.json']
    candidate_path=(Path(descriptor['path']).parent/record['path']).resolve()
    if not candidate_path.is_relative_to(Path(descriptor['path']).parent.resolve()) or digest(candidate_path.read_bytes())!=record['sha256']:
        raise ValueError('candidate coverage request changed')
    candidate=json.loads(candidate_path.read_bytes())['version']
    write_json(check_file,{'baseline':parent,'candidate':candidate,'coverage':coverage,
        'coverageRoot':str(Path(descriptor['path']).parent.resolve()),'version':version,'arm':request['arm'],
        'runtime_sha256':request['runtime_sha256']})
    result=subprocess.run([request['node'],'--input-type=module','-e',code,str(check_file)],cwd=ROOT,
                          text=True,capture_output=True,encoding='utf-8',timeout=30)
    if result.returncode or json.loads(result.stdout)!={'verified':True}:
        raise ValueError('main native coverage proof rejected')
    if not request['task_level'] and not any(row['case_id']==request['case']['case_id'] and row['task_id']==request['case']['task_id'] for row in coverage['cases']):
        raise ValueError('local main case is absent from behavior coverage')
    return coverage

def comparable_request(payload):
    value=copy.deepcopy(payload)
    def text_body(text):
        if not isinstance(text,str):return text
        starts=[0]+[i+1 for i,c in enumerate(text) if c=='\n' and text[i+1:i+2]=='{']
        for start in starts:
            try:body=json.loads(text[start:])
            except (ValueError,TypeError):continue
            if not isinstance(body,dict) or not isinstance(body.get('collaboration'),dict):continue
            collaboration=body['collaboration']
            for key in ('version_id','exposure_id'):collaboration.pop(key,None)
            for row in collaboration.get('incoming_handoffs',[]):
                for key in ('handoff_id','exposure_id','version_id'):row.pop(key,None)
            return text[:start]+json.dumps(body,ensure_ascii=False,sort_keys=True,separators=(',',':'))
        return text
    for message in value.get('messages',[]):
        content=message.get('content')
        if isinstance(content,str):message['content']=text_body(content)
        elif isinstance(content,list):
            for item in content:
                if item.get('type')=='text':item['text']=text_body(item['text'])
    return value

def main_operations(state, start=0):
    result=[]
    for event in state.get('events',[])[start:]:
        if event.get('type')=='main_workflow_operation':
            result.append({key:event[key] for key in ('operation_type','role','stage','mode','kind') if key in event})
        elif event.get('type')=='main_workflow_evidence_retrieved' and event.get('evidence_ids'):
            result.append({'retrieve':event['evidence_ids'],'for_role':event['role']})
    return result

def prepare_main_input(request, output):
    case=request['case'];fixture=output/'input-source'
    manifest=copy_frozen_fixture(resolved(Path(request['base_dir']),case['fixture_dir']),fixture)
    required={'main-entry.json','main-prefix.json'}
    if not required<=set(manifest['files']):raise ValueError('main workflow needs frozen entry and raw request/response prefix')
    state=json.loads((fixture/'controller.json').read_bytes());entry=json.loads((fixture/'main-entry.json').read_bytes())
    if (entry.get('schema_version')!=1 or entry.get('boundary')!='before_main_entry' or
        entry.get('task_id')!=case['task_id'] or state.get('taskId')!=case['task_id'] or
        entry.get('frame_id')!=state.get('current') or state.get('halted') or state.get('pendingAction')):
        raise ValueError('invalid frozen main observation entry')
    if 'source_identity' in entry and entry['source_identity']!={'task_id':case['task_id'],'frame_id':state['current']}:
        raise ValueError('main entry source identity mismatch')
    if request['allow_live']:
        if 'freeze_source.json' not in manifest['files']:
            raise ValueError('live main input requires native trace provenance')
        provenance=json.loads((fixture/'freeze_source.json').read_bytes())
        if (provenance.get('schema_version')!=1 or provenance.get('producer')!='native_main_workflow_trace' or
            provenance.get('task_id')!=case['task_id'] or provenance.get('frame_id')!=state['current'] or
            provenance.get('synthetic') is not False or
            not isinstance(provenance.get('files'),dict) or not {'controller.json','main-entry.json','main-prefix.json','trace-status.json'}<=set(provenance['files'])):
            raise ValueError('invalid native trace provenance')
        for name,identity in provenance['files'].items():
            if name not in manifest['files'] or digest((fixture/name).read_bytes())!=identity:
                raise ValueError('native trace provenance differs from frozen input')
        status=json.loads((fixture/'trace-status.json').read_bytes())
        if (status.get('producer')!='native_main_workflow_trace' or status.get('synthetic') is not False or
            status.get('completed') is not True or status.get('boundary') not in ('waiting_observation','terminal') or
            status.get('failed_requests')!=0 or status.get('task_id')!=case['task_id'] or status.get('frame_id')!=state['current']):
            raise ValueError('native trace is synthetic, incomplete or has a different source identity')
    history=entry.get('solver_history')
    if not isinstance(history,dict) or set(history)!={'actions','cots','observation_frames'} or any(
        not isinstance(history[key],list) for key in history) or len({len(history[key]) for key in history})!=1:
        raise ValueError('complete frozen native Solver history required')
    frame_order={frame['id']:i for i,frame in enumerate(state['frames'])}
    previous=-1
    for fid in history['observation_frames']:
        if not isinstance(fid,str) or f'frames/{fid}.png' not in manifest['files']:
            raise ValueError('Solver history screenshot is not frozen')
        if fid not in frame_order or not previous<frame_order[fid]<frame_order[state['current']]:
            raise ValueError('Solver history contains future, repeated or unowned frames')
        previous=frame_order[fid]
    prefix=json.loads((fixture/'main-prefix.json').read_bytes())
    if not isinstance(prefix,list) or not 1<=len(prefix)<=64 or any(not isinstance(row,dict) or
        set(row)!={'role','payload','output'} or not isinstance(row['role'],str) or
        not isinstance(row['payload'],dict) or not isinstance(row['output'],str) for row in prefix):
        raise ValueError('invalid native main request/response prefix')
    cfg,config_hash=prepare_config(json.loads((fixture/'config.json').read_bytes()),request)
    if (cfg['collaboration_evolution'].get('workflow') or {}).get('hook')!='agent_main':
        raise ValueError('main workflow graph required for both arms')
    original_graph=(state.get('collaborationEvolution') or {}).get('workflow')
    if (original_graph or {}).get('hook')!='agent_main':raise ValueError('original pinned main graph is missing')
    code="import {enforceWorkflowUpdate} from './lib/workflow-update.mjs';let s='';for await(const c of process.stdin)s+=c;const v=JSON.parse(s);console.log(JSON.stringify(enforceWorkflowUpdate(v.parent,v.candidate)));"
    from .evaluation_runner import ROOT
    validation=subprocess.run([request['node'],'--input-type=module','-e',code],cwd=ROOT,
        input=json.dumps({'parent':original_graph,'candidate':request['version']['workflow']}),
        capture_output=True,text=True,encoding='utf-8',timeout=30)
    if validation.returncode:raise ValueError('invalid main workflow update')
    write_json(output/'validated-workflow.json',json.loads(validation.stdout))
    screenshot=(fixture/'frames'/(state['current']+'.png')).read_bytes()
    observation_sync=entry.get('observation_sync')
    if observation_sync and observation_sync.get('source_sha256')!=digest(screenshot):
        raise ValueError('frozen observation synchronization differs from screenshot')
    input_value={'schema_version':1,'task_id':case['task_id'],'role':'main_workflow','intervention_scope':'main_workflow',
        'boundary':'before_main_entry','freeze_files':manifest['files'],'expect':case['expect']}
    write_json(output/'input.json',input_value)
    return dict(case=case,fixture=fixture,manifest=manifest,state=state,entry=entry,prefix=prefix,cfg=cfg,
                config_hash=config_hash,screenshot=screenshot,
                screenshot_hash=digest(encoded({k:v for k,v in manifest['files'].items() if k.startswith('frames/')})))

def make_agent(prepared, request, output, client):
    from .suz_agent import SUZAgent
    from PIL import Image
    import io
    agent=SUZAgent(prepared['cfg'],output,client=client,node=request['node'])
    agent.bridge=FrozenBridge(request,prepared['fixture'])
    agent.instruction=prepared['state']['instruction'];agent.current_screenshot=prepared['screenshot']
    with Image.open(io.BytesIO(prepared['screenshot'])) as image:agent.screen_size=image.size
    entry=prepared['entry'];history=entry['solver_history']
    if 'system_prompt' in entry:
        if not isinstance(entry['system_prompt'],str):raise ValueError('frozen system prompt must be text')
        agent.system_prompt=entry['system_prompt']
    agent.actions=copy.deepcopy(history['actions']);agent.cots=copy.deepcopy(history['cots'])
    agent.observations=[{'screenshot':(prepared['fixture']/'frames'/(fid+'.png')).read_bytes()} for fid in history['observation_frames']]
    agent.observation_sync=entry.get('observation_sync');agent.completion_proposal=entry.get('completion_proposal')
    agent.failed_role_frames={tuple(row) for row in entry.get('failed_role_frames',[])}
    agent.failed_solver_frames=set(entry.get('failed_solver_frames',[]));agent.failure_reviews=entry.get('failure_reviews',{})
    return agent

def main_preflight(request, output):
    prepared=prepare_main_input(request,output)
    from .main_workflow_execution import execute_main_workflow
    class Replay:
        testing=True
        def __init__(self):self.index=0;self.divergence=None
        def complete(self,role,payload):
            row=prepared['prefix'][self.index] if self.index<len(prepared['prefix']) else None
            if row is None or row['role']!=role or comparable_request(row['payload'])!=comparable_request(payload):
                self.divergence={'role':role,'request_sha256':digest(encoded(comparable_request(payload)))}
                raise PrefixDivergence()
            self.index+=1;return row['output']
    client=Replay();agent=make_agent(prepared,request,output,client);start=len(agent.bridge.call('snapshot')['events'])
    try:
        completed=False
        try:
            execute_main_workflow(agent,agent.instruction,prepared['screenshot'])
            completed=True
        except PrefixDivergence:
            if request['arm']=='baseline':raise ValueError('baseline native main prefix differs from frozen original request')
        if completed and client.index!=len(prepared['prefix']):
            if request['arm']=='baseline':raise ValueError('baseline did not consume archived prefix before GUI boundary')
        state=agent.bridge.call('snapshot');operations=main_operations(state,start)
        if client.divergence:operations.append({'input_change':client.divergence})
        result={'schema_version':1,'producer':'native_main_input_preflight','task_id':prepared['case']['task_id'],
            'frame_id':prepared['entry']['frame_id'],
            'runtime_sha256':request['runtime_sha256'],'policy_id':request['version']['policy_id'],
            'model_calls':0,'gui_actions':0,'original_request_equivalent':client.divergence is None,
            'frozen_entry_verified':True,'replayed_calls':client.index,'stopped_on_input_change':client.divergence is not None}
        # Keep native retrieval evidence even though the main-boundary context
        # has no single role payload. This is diagnostic only; coverage and paid
        # operation-difference gates continue to use the same operations.
        exposures=[event for event in state.get('events',[])[start:]
                   if event.get('type')=='collaboration_exposure']
        write_json(output/'main-preflight.json',{'operations':operations,'result':result,
                                               'retrieval_exposures':exposures})
        write_json(output/'preflight-result.json',result);write_json(output/'context.json',{'payload':{},'images':[]})
        return result
    finally:agent.bridge.close();agent.bridge=None

def run_main_local(request, output, meter_factory, coverage_proof=None):
    prepared=prepare_main_input(request,output)
    # A separate no-model baseline validation is required by background coverage;
    # standalone live evaluation also verifies the archive's native baseline.
    if request['allow_live']:
        proof=coverage_proof if coverage_proof is not None else validate_paid_main_request(request)
        row=next((row for row in proof['cases'] if row['case_id']==request['case']['case_id'] and row['task_id']==request['case']['task_id']),None)
        if row is None or digest((output/'input.json').read_bytes())!=row[request['arm']]['preflight']['input.json']['sha256']:
            raise ValueError('paid main frozen input differs from pinned native coverage')
        reference=copy.deepcopy(request);source=prepared['state'].get('collaborationEvolution') or {}
        if (source.get('workflow') or {}).get('hook')!='agent_main':
            raise ValueError('live main evaluation needs the original pinned main workflow')
        reference['version']={'id':'frozen-reference','policy_id':source['version_id'],'experiences':source['experiences'],
                              **{k:source[k] for k in ('workflow','execution_policy') if k in source}}
        reference['arm']='baseline';check_dir=output/'native-reference';check_dir.mkdir()
        reference['output_dir']=str(check_dir);main_preflight(reference,check_dir)
    meter=meter_factory(prepared['cfg'],output);agent=None
    try:
        from .main_workflow_execution import execute_main_workflow
        agent=make_agent(prepared,request,output,meter);start=len(agent.bridge.call('snapshot')['events'])
        response,actions,info=execute_main_workflow(agent,agent.instruction,prepared['screenshot'])
        state=agent.bridge.call('snapshot');execution=state.get('mainWorkflowExecution') or {}
        finished=execution.get('status') in ('waiting_observation','terminal')
        accepted=finished and (bool(state.get('pendingAction')) if actions not in (['DONE'],['FAIL']) else bool(state.get('halted')))
        answer={'response':response,'actions':actions,'info':info}
        matched,checks=check_expectations(prepared['case']['expect'],answer,state)
        summary={'producer':'native_workflow_execution','boundary':'agent_main','stopped_before_gui':True,
                 'completed':finished,'operations':main_operations(state,start)}
        write_json(output/'final-controller.json',state)
        write_json(output/'local-result.json',{'accepted':accepted,'expectations_matched':matched,'checks':checks,
            'requires_interaction':actions not in (['DONE'],['FAIL']),'gui_actions':0,'task_success':None,'workflow':summary})
        return {'meter':meter,'accepted':accepted,'false_accept':accepted and not matched,'quality_score':int(accepted and matched),
            'config_sha256':prepared['config_hash'],'screenshot_sha256':prepared['screenshot_hash'],
            'model':json.dumps({'role':prepared['cfg']['role_model'],'solver':prepared['cfg']['solver_model']},sort_keys=True),'workflow':summary}
    except BaseException as error:error.evaluation_meter=meter;raise
    finally:
        if agent is not None:agent.bridge.close();agent.bridge=None
