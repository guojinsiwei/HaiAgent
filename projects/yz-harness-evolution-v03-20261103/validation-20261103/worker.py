import os,sys,json,time,socket,subprocess,hashlib
from pathlib import Path
R=Path(__file__).parent;C=Path('/data/share/lizh639/gui-seed-selection-20261030')
arm,case,mode,limit=sys.argv[1:];assert arm in ('A','B') and mode in ('validate','live','repeat','shared')
f=R/'fixtures'/case;meta=json.loads((f/'freeze.json').read_text())
for name,h in meta['files'].items():assert hashlib.sha256((f/name).read_bytes()).hexdigest()==h
for name,h in json.loads((R/'code-lock.json').read_text())[arm].items():
 base=R/'candidate/yz_source' if arm=='B' else C/'engineering-expanded-20261102/baseline/yz_source'
 assert hashlib.sha256((base/name).read_bytes()).hexdigest()==h
out=R/mode/case/arm;out.mkdir(parents=True,exist_ok=False)
code=R/'candidate/yz_source' if arm=='B' else C/'engineering-expanded-20261102/baseline/yz_source'
sys.path.insert(0,str(code));import python.suz_agent as src
from python.runtime import MeteredClient,RunStop
cfg=json.loads((f/'config.json').read_text());cfg.pop('shared_budget',None);cfg.pop('provider_key_file',None);cfg.pop('context_evolution',None)
cfg.update(allow_live=mode in ('live','repeat'),monetary_limits_disabled=False,budget_cny=float(limit),max_requests=2,max_seconds=1000,request_timeout=900,first_response_timeout=600,stream_idle_timeout=300,transport_recoveries=0,provider_hold_file=str(R/'provider-hold.json'))
original_payload=json.loads((f/'payload.json').read_text());original=json.loads((f/'response.json').read_text())['choices'][0]['message']['content']
if mode=='shared':
 assert json.loads((R/'preflight'/case/'result.json').read_text())['changed'] is False
 original=[json.loads(line)['output'] for line in (R/'live'/case/'A/agent.jsonl').read_text().splitlines() if json.loads(line).get('event')=='role_output' and json.loads(line).get('role')=='planner'][-1]
preview=json.loads((R/'preflight'/case/(arm+'-context.json')).read_text())
settings={k:original_payload.get(k) for k in ('model','temperature','max_tokens','reasoning_effort')}
class Boundary(BaseException):pass
class Meter(MeteredClient):
 def _complete_once(self,role,payload,*a,**kw):
  if {k:payload.get(k) for k in settings}!=settings:raise Boundary('model settings changed')
  return super()._complete_once(role,payload,*a,**kw)
class Bridge:
 def __init__(self,a=arm):self.p=subprocess.Popen([str(C/'environments/osworld/yz/.venv/bin/node'),str(R/'controller.mjs'),'serve',case,a],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=(out/('controller-'+a+'-error.log')).open('w'),text=True)
 def call(self,op,**kw):
  self.p.stdin.write(json.dumps({'op':op,**kw})+'\n');self.p.stdin.flush();line=self.p.stdout.readline()
  if not line:raise RuntimeError('controller exited')
  v=json.loads(line)
  if op=='apply':
   with (out/'gate.jsonl').open('a') as h:h.write(json.dumps({'role':kw['role'],'value':kw['value'],'ok':v['ok'],'error':v.get('error')})+'\n')
  if not v['ok']:raise ValueError(v['error'])
  return v['result']
 def close(self):self.p.stdin.close();self.p.wait(timeout=10)
meter=Meter(cfg,out);logical=0;report={'case':case,'arm':arm,'mode':mode,'kind':meta['kind'],'split':meta['split'],'started':time.time(),'gui_actions':0,'settings':settings}
def complete(role,payload):
 global logical
 logical+=1
 if role!='planner':raise Boundary('new role required')
 if logical==1:
  assert payload['messages'][0]==original_payload['messages'][0]
  assert payload['messages'][1]['content'][1:]==original_payload['messages'][1]['content'][1:]
  assert json.loads(payload['messages'][1]['content'][0]['text'])==preview['payload']
  if arm=='A':assert payload==original_payload
  (out/'initial-payload.json').write_text(json.dumps(payload));report['initial_payload_sha256']=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
  report['input_verified']=True
  if mode in ('validate','shared'):return original
 if mode in ('validate','shared'):raise Boundary('original_error_reproduced')
 if not os.environ.get('LOCAL_V03_CREDENTIAL_READY'):
  with socket.socket(socket.AF_UNIX) as s:
   s.settimeout(10);s.connect(str(C/'control/tao-fallback/credential.sock'));s.sendall(b'credential');v=json.loads(s.recv(16384))
  os.environ[cfg.get('api_key_env','SUZ_API_KEY')]=v['key'];os.environ['LOCAL_V03_CREDENTIAL_READY']='ready'
 return meter.complete(role,payload)
agent=src.SUZAgent(cfg,out,client=type('Client',(),{'complete':staticmethod(complete)})(),node=str(C/'environments/osworld/yz/.venv/bin/node'))
saved=json.loads((f/'agent-state.json').read_text());agent.instruction=saved['instruction'];agent.observation_sync=saved['observation_sync'];agent.screen_size=tuple(saved['screen_size']);agent.bridge=Bridge()
try:
 (out/'initial-controller.json').write_text(json.dumps(agent.bridge.call('snapshot')))
 ok=agent._role('planner',None);report['status']='gate_passed' if ok else 'protocol_unresolved'
except Boundary as e:report.update(status=str(e))
except RunStop as e:report.update(status='transport_or_budget_interruption',error=str(e))
except BaseException as e:report.update(status='engineering_error',error=type(e).__name__+':'+str(e))
finally:
 report.update(finished=time.time(),calls=len(meter.calls),spent_cny=meter.spent,ledger_closed=all(x['status'] in ('settled','not_sent') for x in meter.calls.values()),logical_calls=logical)
 try:(out/'final-controller.json').write_text(json.dumps(agent.bridge.call('snapshot')))
 finally:agent.bridge.close()
 (out/'result.json').write_text(json.dumps(report,indent=2));print(json.dumps(report))
