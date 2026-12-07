"""Bounded frozen Solver comparison; stops at native proposal/next-role boundary."""
from pathlib import Path
import argparse,copy,hashlib,json,os,subprocess,sys,time
parser=argparse.ArgumentParser()
for name in ['runtime','fixture','registry','node','output','preflight']:parser.add_argument('--'+name,required=True)
parser.add_argument('--arm',choices=['baseline','candidate'],required=True)
parser.add_argument('--mode',choices=['offline','live'],default='offline')
parser.add_argument('--authorization');a=parser.parse_args()
root=Path(__file__).resolve().parent;runtime=Path(a.runtime);fixture=Path(a.fixture);out=Path(a.output)
out.mkdir(parents=True,exist_ok=False)
read=lambda p:json.loads(Path(p).read_bytes())
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
freeze=read(fixture/'freeze.json');preflight=read(Path(a.preflight)/'preflight.json')
assert preflight['original_request_exact'] and preflight['nonintervention_equal']
assert sha(fixture/'freeze.json')==preflight['source_freeze_sha256']
for name,digest in freeze['files'].items():
    p=(fixture/name).resolve();assert p.is_relative_to(fixture.resolve()) and sha(p)==digest
sys.path.insert(0,str(runtime/'yz_source'))
import python.suz_agent as src
from python.runtime import MeteredClient,RunStop
from native_gate import evaluate_solver,enrich_rpc

cfg=read(fixture/'config.json')
for key in ['shared_budget','provider_key_file','collaboration_registry','collaboration_learning','collaboration_evolution','context_evolution','harness_evolution']:cfg.pop(key,None)
cfg.update(allow_live=a.mode=='live',monetary_limits_disabled=False,budget_cny=1.5,max_requests=2,
           max_seconds=1000,request_timeout=900,first_response_timeout=600,stream_idle_timeout=300,
           transport_recoveries=0,provider_hold_file=str(root/'provider-hold.json'),
           transport_gate_directory=str(root/'control/transport'),controller_gate_directory=str(root/'control/controller'))
if a.mode=='live':
    auth=read(a.authorization)
    assert auth['status']=='approved' and auth['budget_cny']==3 and auth['max_model_requests']==16
    assert auth['runtime_sha256']==preflight['runtime_sha256'] and auth['gui_actions']==0
    assert sha(Path(a.preflight)/'preflight.json') in auth['preflight_sha256']
    assert not (root/'USER-STOP.json').exists()
    cfg['shared_budget']={'path':str(root/'budget.sqlite'),'bucket':'solver-local','total_limit_cny':3,'bucket_limit_cny':3}
    assert os.environ.get(cfg.get('api_key_env','SUZ_API_KEY')),'credential not provided'
meter=MeteredClient(cfg,out) if a.mode=='live' else None
expected=read(Path(a.preflight)/(a.arm+'-request.json'))
original=read(fixture/'response.json')['choices'][0]['message']['content']
calls=0
class OfflineBoundary(BaseException):pass
def complete(role,payload):
    global calls
    calls+=1
    assert role=='solver' and calls<=2
    if calls==1:assert payload==expected,'initial request differs from verified preflight'
    if a.mode=='offline':
        if calls>1:raise OfflineBoundary('native repair required; archived continuation withheld')
        return original
    assert not (root/'USER-STOP.json').exists()
    return meter.complete(role,payload)
class Bridge:
    def __init__(self):
        self.log=(out/'controller.stderr.log').open('w')
        self.p=subprocess.Popen([a.node,str(root/'solver_contexts.mjs'),a.runtime,a.fixture,a.registry,
            str(out/'contexts'),a.arm],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.log,text=True)
    def call(self,op,**kw):
        kw=enrich_rpc(op,kw,cfg)
        self.p.stdin.write(json.dumps({'op':op,**kw})+'\n');self.p.stdin.flush()
        line=self.p.stdout.readline()
        if not line:raise RuntimeError('frozen bridge exited')
        value=json.loads(line)
        if not value['ok']:raise ValueError(value['error'])
        return value['result']
    def close(self):
        self.p.stdin.close();self.p.wait(timeout=10);self.log.close()

agent=src.SUZAgent(cfg,out,client=type('CapturedClient',(),{'complete':staticmethod(complete)})(),node=a.node)
saved=read(fixture/'agent-state.json');agent.instruction=saved['instruction'];agent.observation_sync=saved['observation_sync']
agent.screen_size=tuple(saved['screen_size']);agent.bridge=Bridge()
report={'mode':a.mode,'arm':a.arm,'fixture':str(fixture),'runtime_sha256':preflight['runtime_sha256'],
        'started':time.time(),'gui_actions':0,'task_success':None,'semantic_quality':'requires_predeclared_review'}
try:
    agent.guidance=agent.bridge.call('context',role='solver')
    if cfg.get('goal_policy_v061'):agent.guidance['payload']['public_answer_contract']=src.answer_contract(agent.instruction)
    result=agent.call_llm(read(fixture/'native-payload.json'),saved['native_model'])
    (out/'adapted-response.txt').write_text(result,encoding='utf-8')
    report['evaluation']=evaluate_solver(agent,result,agent.bridge)
    report['status']=report['evaluation']['status']
except src.ControlYield as error:
    report.update(status='needs_control_continuation',reason=error.reason,control_request=error.request)
    if error.request is not None:
        try:report['control_gate']=agent.bridge.call('control',value=error.request)
        except (ValueError,TypeError) as failed:report.update(status='control_rejected',reason=str(failed))
except OfflineBoundary as error:report.update(status='offline_boundary',reason=str(error))
except RunStop as error:report.update(status='transport_or_budget_stop',reason=str(error))
except BaseException as error:report.update(status='engineering_error',reason=type(error).__name__+': '+str(error))
finally:
    (out/'final-controller.json').write_text(json.dumps(agent.bridge.call('snapshot')),encoding='utf-8')
    agent.bridge.close()
    report.update(finished=time.time(),logical_calls=calls,actual_model_calls=len(meter.calls) if meter else 0,
                  accounted_cny=meter.spent if meter else 0,
                  ledger_closed=all(x['status'] in ['settled','not_sent'] for x in meter.calls.values()) if meter else True)
    (out/'result.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='evaluation'}))
