"""Freeze real Solver calls following unresolved citation failures; exact prefix only.

No network model transport or GUI adapter is called. Replays archived responses
only while generated requests AND returned action batches match the old run.
"""
from pathlib import Path
import argparse,base64,copy,hashlib,json,shutil,sys

parser=argparse.ArgumentParser();parser.add_argument('--source',required=True);parser.add_argument('--code',required=True)
parser.add_argument('--output',required=True);parser.add_argument('--config',required=True);parser.add_argument('--node',required=True)
args=parser.parse_args();source=Path(args.source);out=Path(args.output);out.mkdir(parents=True,exist_ok=False)
sys.path.insert(0,str(Path(args.code)))
from python.suz_agent import SUZAgent
from python.runtime import MeteredClient,OutputTruncated,EmptyOutput,TransientTransport

cfg=json.loads(Path(args.config).read_bytes())
cfg.pop('provider_key_file',None);cfg.pop('shared_budget',None)
cfg.update(task_id=json.loads((source/'controller.json').read_bytes())['taskId'],allow_live=False,mode='suz')
responses={json.loads(line)['id']:json.loads(line) for line in (source/'model-responses.jsonl').open() if line.strip()}
stream=(source/'model-requests.jsonl').open();prefix=[];records=[];seen=0;normal=None
class Finished(BaseException):pass
class Mismatch(BaseException):pass
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def freeze(label,payload,state,response):
    f=out/'fixtures'/label;f.mkdir(parents=True)
    values={'controller.json':state,'config.json':cfg,'payload.json':payload,'response.json':response,
            'guidance.json':agent.guidance,'native-payload.json':agent._captured_native,'prefix.json':prefix,
            'agent-state.json':{'observation_sync':agent.observation_sync,'screen_size':agent.screen_size,
                               'instruction':agent.instruction,'native_model':agent._captured_model}}
    for name,value in values.items():(f/name).write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
    shutil.copytree(out/'replay/frames',f/'frames')
    files={str(p.relative_to(f)):hashlib.sha256(p.read_bytes()).hexdigest() for p in f.rglob('*') if p.is_file()}
    (f/'freeze.json').write_text(json.dumps({'role':'solver','request_id':seen,'source':str(source),
        'task_id':state['taskId'],'capture_state':'exact original requests/actions up to this real pre-call boundary',
        'kind':label.split('-')[0],'files':files,'gui_actions':0,'model_calls':0},indent=2))
    records.append({'fixture':str(f),'role':'solver','request_id':seen,'step':state['step'],
                    'errors':state.get('activeRoleErrors'),'request_sha256':digest(payload)})

def complete(role,payload):
    global seen,normal
    expected=json.loads(next(stream));seen=expected['id']
    if role!=expected['role'] or payload!=expected['payload']:
        (out/'mismatch.json').write_text(json.dumps({'request_id':seen,'role':role,'expected_sha256':digest(expected['payload']),'actual_sha256':digest(payload)}))
        raise Mismatch(f'request {seen} differs; later observations withheld')
    prefix.append({'id':seen,'role':role,'payload_sha256':digest(payload),'response_sha256':digest(responses.get(seen))})
    if role=='solver' and len(payload['messages'])==2:
        state=agent.bridge.call('snapshot');errors=state.get('activeRoleErrors',{})
        active=errors.get('planner',{})
        if normal is None and not errors and state['step']>=1:
            freeze('normal-'+str(seen),payload,state,responses.get(seen));normal=seen
        if active.get('step')==state['step'] and 'unknown or missing evidence IDs' in active.get('reason',''):
            freeze('citation-failure-'+str(seen),payload,state,responses.get(seen));raise Finished()
    if seen>250:raise Finished()
    if seen not in responses:raise TransientTransport('historical failed transport')
    response=responses[seen]
    if response['choices'][0].get('finish_reason')=='length':raise OutputTruncated('historical truncated output')
    value=response['choices'][0]['message'].get('content')
    if not value or not value.strip():raise EmptyOutput('historical empty output')
    return value
class Replay(MeteredClient):
    def _complete_once(self,role,payload,*a,**k):return complete(role,payload)

work=out/'replay';work.mkdir();agent=SUZAgent(cfg,work,client=Replay(cfg,work),node=args.node)
original=agent.call_llm
def capture_native(payload,model):
    agent._captured_native=copy.deepcopy(payload);agent._captured_model=model
    return original(payload,model)
agent.call_llm=capture_native
error=None
try:
    for p in sorted((source/'method-ipc').glob('*.request.json'),key=lambda p:p.stat().st_mtime):
        value=json.loads(p.read_bytes())
        if value['op']=='set_prompt':agent.system_prompt=value['value']
        elif value['op']=='feedback':agent.record_feedback(value['status'],value.get('message',''))
        elif value['op']=='predict':
            observation={'screenshot':base64.b64decode(value['screenshot'])}
            if 'observation_sync' in value:observation['observation_sync']=value['observation_sync']
            response=agent.predict(value['instruction'],observation)
            old=p.with_name(p.name.replace('request','response'))
            expected=json.loads(old.read_bytes())['value'] if old.exists() else None
            if expected is None or response[1]!=expected.get('actions'):raise Mismatch('actions differ; later observations withheld')
except Finished:pass
except BaseException as exc:error=type(exc).__name__+': '+str(exc)
finally:
    agent.close();stream.close()
    result={'source':str(source),'records':records,'matched_prefix_requests':len(prefix),'error':error,'model_calls':0,'gui_actions':0}
    (out/'capture-result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
