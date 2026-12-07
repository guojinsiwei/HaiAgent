"""Build the actual CM Solver request without constructing any paid client."""
from pathlib import Path
import argparse,copy,hashlib,json,subprocess,sys,types
parser=argparse.ArgumentParser()
for name in ['runtime','fixture','registry','node','output']:parser.add_argument('--'+name,required=True)
a=parser.parse_args();root=Path(__file__).resolve().parent;runtime=Path(a.runtime);fixture=Path(a.fixture);out=Path(a.output)
out.mkdir(parents=True,exist_ok=False)
manifest=json.loads((fixture/'freeze.json').read_bytes())
for name,digest in manifest['files'].items():
    p=(fixture/name).resolve();assert p.is_relative_to(fixture.resolve())
    assert hashlib.sha256(p.read_bytes()).hexdigest()==digest,name
subprocess.run([a.node,str(root/'solver_contexts.mjs'),str(runtime),str(fixture),a.registry,str(out)],check=True,capture_output=True)
sys.path.insert(0,str(runtime/'yz_source'))
from python.suz_agent import SUZAgent,answer_contract
original=json.loads((fixture/'payload.json').read_bytes());native=json.loads((fixture/'native-payload.json').read_bytes())
saved=json.loads((fixture/'agent-state.json').read_bytes());cfg=json.loads((fixture/'config.json').read_bytes())
class Captured(BaseException):pass
class Capture:
    def complete(self,role,payload):
        assert role=='solver';self.payload=copy.deepcopy(payload);raise Captured()
results=[];payloads={}
contexts={}
for arm in ['baseline','candidate']:
    context=json.loads((out/(arm+'-context.json')).read_bytes());client=Capture()
    if cfg.get('goal_policy_v061'):
        context['payload']['public_answer_contract']=answer_contract(saved['instruction'])
    contexts[arm]=copy.deepcopy(context)
    obj=types.SimpleNamespace(guidance=context,mode='suz',config=cfg,observation_sync=saved.get('observation_sync'),
                              client=client,_audit=lambda *args:None)
    try:SUZAgent.call_llm(obj,copy.deepcopy(native),saved['native_model'])
    except Captured:pass
    else:raise AssertionError('request capture boundary not reached')
    payloads[arm]=client.payload
    (out/(arm+'-request.json')).write_text(json.dumps(client.payload,ensure_ascii=False),encoding='utf-8')
    results.append({'arm':arm,'experiences':len(context['payload'].get('collaboration',{}).get('experiences',[]))})
baseline_exact=payloads['baseline']==original
left=copy.deepcopy(contexts['baseline']);right=copy.deepcopy(contexts['candidate'])
right['payload'].pop('collaboration',None)
from python.suz_agent import INTERRUPTION_POLICY
# Native collaboration appends its rules before the Python observation-sync suffix.
rules_file=runtime/'yz_source/src/collaboration-experience.mjs'
text=rules_file.read_text(encoding='utf-8')
rules=text.split('export const COLLABORATION_RULES=`',1)[1].split('`;',1)[0]
if contexts['candidate']['payload'].get('collaboration'):
    assert right['system']==left['system']+'\n'+rules
    right['system']=left['system']
assert left==right,'nonintervention native guidance changed'
def stripped(payload,context):
    value=copy.deepcopy(payload);prefix=context['system']
    if saved.get('observation_sync'):prefix+='\n'+INTERRUPTION_POLICY
    expected=copy.deepcopy(context['payload'])
    if saved.get('observation_sync'):expected['observation_sync']=saved['observation_sync']
    matches=[]
    for message in value['messages']:
        for block in message['content'] if isinstance(message.get('content'),list) else []:
            if block.get('type')=='text' and block.get('text','').startswith(prefix+'\n'):
                assert json.loads(block['text'][len(prefix)+1:])==expected
                matches.append(block);block['text']='<VERIFIED_NATIVE_GUIDANCE>'
    assert len(matches)==1,'expected exactly one native guidance block'
    return value
assert stripped(payloads['baseline'],contexts['baseline'])==stripped(payloads['candidate'],contexts['candidate']), 'nonintervention request differs'
# Candidate differences must be confined to the single native guidance text.
old=payloads['baseline'];new=payloads['candidate'];changed=[]
if len(old['messages'])==len(new['messages']):
    for mi,(left,right) in enumerate(zip(old['messages'],new['messages'])):
        if left!=right:changed.append(mi)
else:changed=['message_count']
result={'runtime_sha256':json.loads((out/'summary.json').read_bytes())['runtime_sha256'],
        'original_request_exact':baseline_exact,'nonintervention_equal':True,'input_changed':old!=new,'changed_messages':changed,
        'arms':results,'model_calls':0,'gui_actions':0,'source_freeze_sha256':hashlib.sha256((fixture/'freeze.json').read_bytes()).hexdigest()}
(out/'preflight.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
if not baseline_exact:raise SystemExit('Original request mismatch; paid validation forbidden')
