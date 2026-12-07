import os,sys,json,time,socket,subprocess,hashlib,copy
from pathlib import Path
R=Path(__file__).resolve().parent;C=Path('/data/share/lizh639/gui-seed-selection-20261030')
arm,case,mode=sys.argv[1:];assert arm in ('A','B');assert mode in ('validate','live','repeat')
f=R/'fixtures'/case;meta=json.loads((f/'freeze.json').read_text())
for name,h in meta['files'].items():assert hashlib.sha256((f/name).read_bytes()).hexdigest()==h
out=R/mode/case/arm;out.mkdir(parents=True,exist_ok=True);assert not (out/'result.json').exists() and not (out/'cost-ledger.jsonl').exists()
code=R/('baseline' if arm=='A' else 'candidate')/'yz_source'
if (R/'code-lock.json').exists():
 for name,h in json.loads((R/'code-lock.json').read_text())[arm].items():assert hashlib.sha256((code/name).read_bytes()).hexdigest()==h
sys.path.insert(0,str(code));import python.suz_agent as src
from python.runtime import MeteredClient,RunStop
cfg=json.loads((f/'config.json').read_text());cfg.pop('shared_budget',None);cfg.pop('provider_key_file',None)
cfg.update(allow_live=mode!='validate',monetary_limits_disabled=False,budget_cny=3,max_requests=2,max_seconds=1000,request_timeout=900,first_response_timeout=600,stream_idle_timeout=300,transport_recoveries=0,provider_hold_file=str(R/'provider-hold.json'))
expected=json.loads((f/'payload.json').read_text());original=json.loads((f/'response.json').read_text())['choices'][0]['message']['content']
settings={k:expected.get(k) for k in ('model','temperature','max_tokens','reasoning_effort')}
class Boundary(BaseException):pass
class Mismatch(BaseException):pass
class Meter(MeteredClient):
 def _complete_once(self,role,payload,*a,**kw):
  if {k:payload.get(k) for k in settings}!=settings:raise Boundary('model_setting_change_blocked_before_send')
  with (out/'model-requests.jsonl').open('a') as h:h.write(json.dumps({'role':role,'payload':payload})+'\n')
  return super()._complete_once(role,payload,*a,**kw)
class Bridge:
 def __init__(self):self.p=subprocess.Popen([str(C/'environments/osworld/yz/.venv/bin/node'),str(R/'controller.mjs'),str(code),str(f)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=(out/'controller-error.log').open('w'),text=True)
 def call(self,op,**kw):
  self.p.stdin.write(json.dumps({'op':op,**kw})+'\n');self.p.stdin.flush();line=self.p.stdout.readline()
  if not line:raise RuntimeError('controller exited: '+(out/'controller-error.log').read_text()[-1000:])
  v=json.loads(line)
  if op=='apply':
   with (out/'gate.jsonl').open('a') as h:h.write(json.dumps({'role':kw['role'],'value':kw['value'],'ok':v['ok'],'error':v.get('error')})+'\n')
  if not v['ok']:raise ValueError(v['error'])
  return v['result']
 def close(self):self.p.stdin.close();self.p.wait(timeout=10)
meter=Meter(cfg,out);logical=0;report={'id':case,'arm':arm,'mode':mode,'kind':meta['kind'],'split':meta['split'],'role':meta['role'],'stage':meta['stage'],'benchmark':meta['benchmark'],'started':time.time(),'gui_actions':0,'settings':settings}
def complete(role,payload):
 global logical
 logical+=1
 if logical==1:
  (out/'initial-payload.json').write_text(json.dumps(payload))
  report['input_sha256']=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
  report['original_input_sha256']=hashlib.sha256(json.dumps(expected,sort_keys=True).encode()).hexdigest()
  if role!=meta['role']:raise Mismatch('unexpected role before frozen entry')
  actual_user=payload['messages'][1]['content'];expected_user=expected['messages'][1]['content']
  if actual_user[1:]!=expected_user[1:]:raise Mismatch('nonintervention screenshots changed')
  if arm=='B':
   actual_text=actual_user[0]['text'];expected_text=expected_user[0]['text']
   try:
    actual_value=json.loads(actual_text);expected_value=json.loads(expected_text)
    for row in actual_value.get('visual',{}).get('transitions',[]):
     action=row.get('action')
     if isinstance(action,dict) and set(action)=={'$ref'}:
      parts=action['$ref'].split('/')
      if len(parts)!=4 or parts[1]!='evidence' or parts[3]!='action':raise Mismatch('unexpected context reference')
      row['action']=copy.deepcopy(actual_value['evidence'][parts[2]]['action'])
    if actual_value!=expected_value:raise Mismatch('nonintervention context changed')
   except json.JSONDecodeError:
    if actual_text!=expected_text:raise Mismatch('non-JSON role input changed')
  report['same_images_and_context']=True
  if arm=='A' and (role!=meta['role'] or payload!=expected):
   (out/'mismatch.json').write_text(json.dumps({'expected':expected,'actual':payload}));raise Mismatch('rehydrated target request differs')
  if mode=='validate' or meta['kind']!='normal':
   report['frozen_first_response_replayed']=True;return original
 if mode=='validate':raise Boundary('original_error_reproduced')
 if 'LOCAL_REGRESSION_CREDENTIAL' not in os.environ:
  with socket.socket(socket.AF_UNIX) as s:
   s.settimeout(10);s.connect(str(C/'control/tao-fallback/credential.sock'));s.sendall(b'credential');v=json.loads(s.recv(16384))
  os.environ[cfg.get('api_key_env','SUZ_API_KEY')]=v['key'];os.environ['LOCAL_REGRESSION_CREDENTIAL']='ready'
 return meter.complete(role,payload)
agent=src.SUZAgent(cfg,out,client=type('Client',(),{'complete':staticmethod(complete)})(),node=str(C/'environments/osworld/yz/.venv/bin/node'))
saved=json.loads((f/'agent-state.json').read_text());agent.instruction=saved['instruction'];agent.observation_sync=saved['observation_sync'];agent.screen_size=tuple(saved['screen_size']);agent.bridge=Bridge()
try:
 before=agent.bridge.call('snapshot');(out/'initial-controller.json').write_text(json.dumps(before))
 ok=agent._role(meta['role'],meta['stage']);report['status']='gate_passed' if ok else 'protocol_unresolved'
except Mismatch as e:report.update(status='fixture_unavailable',error=str(e))
except Boundary as e:report.update(status='original_error_reproduced' if str(e)=='original_error_reproduced' else 'test_boundary',error=str(e))
except RunStop as e:report.update(status='transport_or_budget_interruption',error=str(e))
except BaseException as e:report.update(status='engineering_error',error=type(e).__name__+':'+str(e))
finally:
 report.update(finished=time.time(),calls=len(meter.calls),spent_cny=meter.spent,ledger_closed=all(x['status'] in ('settled','not_sent') for x in meter.calls.values()),logical_calls=logical)
 try:
  (out/'final-controller.json').write_text(json.dumps(agent.bridge.call('snapshot')))
  report['schedule_comparison']=agent.bridge.call('compare_schedule')
 finally:agent.bridge.close()
 (out/'result.json').write_text(json.dumps(report,indent=2));print(json.dumps(report))
