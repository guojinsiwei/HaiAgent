"""Exact shadow-prefix replay: zero network model requests and zero GUI actions."""
import json,sys,base64,hashlib,shutil,os,time
from pathlib import Path
R=Path(__file__).resolve().parent;C=Path('/data/share/lizh639/gui-seed-selection-20261030')
case=sys.argv[1];meta=next(x for x in json.loads((R/'selection.json').read_text()) if x['id']==case)
source=C/meta['path'];code=R/'candidate/yz_source';sys.path.insert(0,str(code))
import python.suz_agent as module
from python.runtime import MeteredClient,OutputTruncated,EmptyOutput,TransientTransport
cfg=json.loads((C/'engineering-expanded-20261102/fixtures'/case/'config.json').read_text())
cfg.pop('provider_key_file',None);cfg.pop('shared_budget',None);cfg.update(task_id=meta['task'],allow_live=False,mode='suz',context_evolution={'schema_version':1,'mode':'shadow','min_samples':2})
folder=R/'capture'/case;folder.mkdir(parents=True,exist_ok=False)
requests=(source/'model-requests.jsonl').open();responses={}
for line in (source/'model-responses.jsonl').open():
 v=json.loads(line)
 if v['id']>meta['request_id']:break
 responses[v['id']]=v
class Stop(BaseException):pass
class Mismatch(BaseException):pass
records=[];seen=0;prefix=[]
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def complete(role,payload):
 global seen
 expected=json.loads(next(requests));seen=expected['id']
 if role!=expected['role'] or payload!=expected['payload']:
  (folder/'mismatch.json').write_text(json.dumps({'id':seen,'role':role,'expected_hash':digest(expected['payload']),'actual_hash':digest(payload)}));raise Mismatch('request '+str(seen)+' differs')
 prefix.append({'id':seen,'role':role,'payload_sha256':digest(payload),'response_sha256':digest(responses.get(seen))})
 if seen==meta['request_id']:
  assert len(payload['messages'])==2 and role=='planner'
  f=R/'fixtures'/case;f.mkdir(parents=True,exist_ok=False)
  state=agent.bridge.call('snapshot')
  for name,value in [('controller.json',state),('config.json',cfg),('payload.json',payload),('response.json',responses[seen]),('prefix.json',prefix),('agent-state.json',{'observation_sync':agent.observation_sync,'screen_size':agent.screen_size,'instruction':agent.instruction})]:
   (f/name).write_text(json.dumps(value))
  shutil.copytree(folder/'frames',f/'frames')
  locked={str(p.relative_to(f)):hashlib.sha256(p.read_bytes()).hexdigest() for p in f.rglob('*') if p.is_file()}
  ledger=state.get('contextEvolution',{})
  (f/'freeze.json').write_text(json.dumps({**meta,'prefix_requests':seen-1,'capture_state':'actual shadow prefix, exact requests and actions, pre-call','learner_revision':ledger.get('revision',0),'files':locked},indent=2))
  records.append({'status':'captured','request_id':seen,'learner_revision':ledger.get('revision',0)});raise Stop()
 if seen>meta['request_id']:raise Mismatch('target missed')
 if seen not in responses:raise TransientTransport('historical failed transport')
 response=responses[seen]
 if response['choices'][0].get('finish_reason')=='length':raise OutputTruncated('historical output truncation')
 content=response['choices'][0]['message'].get('content')
 if not content or not content.strip():raise EmptyOutput('historical empty output')
 return content
class Replay(MeteredClient):
 def _complete_once(self,role,payload,*args,**kwargs):return complete(role,payload)
agent=module.SUZAgent(cfg,folder,client=Replay(cfg,folder),node=str(C/'environments/osworld/yz/.venv/bin/node'))
try:
 for p in sorted((source/'method-ipc').glob('*.request.json'),key=lambda x:x.stat().st_mtime):
  v=json.loads(p.read_text())
  if v['op']=='set_prompt':agent.system_prompt=v['value']
  elif v['op']=='feedback':agent.record_feedback(v['status'],v.get('message',''))
  elif v['op']=='predict':
   observation={'screenshot':base64.b64decode(v['screenshot'])}
   if 'observation_sync' in v:observation['observation_sync']=v['observation_sync']
   result=agent.predict(v['instruction'],observation)
   q=p.with_name(p.name.replace('request','response'));expected=json.loads(q.read_text())['value'] if q.exists() else None
   if expected is None or result[1]!=expected.get('actions'):raise Mismatch('actions diverged; later historical frames withheld')
except Stop:pass
except BaseException as e:records.append({'status':'prefix_unavailable','seen':seen,'error':type(e).__name__+':'+str(e)})
finally:
 if agent.bridge:agent.close()
 report={'case':case,'records':records,'matched_requests':len(prefix),'gui_actions':0,'model_calls':0}
 (folder/'capture-status.json').write_text(json.dumps(report,indent=2));print(json.dumps(report))
