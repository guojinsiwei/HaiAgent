import re,base64,gzip,json,datetime
from pathlib import Path
def lines(f):
 if f.exists():
  for line in f.open():
   if line.endswith('\n'): yield json.loads(line)
def fields(x,s):
 return {k:x[k] for k in s.split() if k in x}
a={'asof':datetime.datetime.now(datetime.timezone.utc).isoformat(),'attempts':{}}
for f in Path('runs').glob('*/*/delta_v4/attempt-*/audit/device/kz/*.jsonl'):
 d=f.parents[3]
 if json.loads(f.open().readline())['time'] > '2026-12-23T02:50:51.000Z':continue
 r=a['attempts'][str(d)]={'events':[],'source':str(f)}
 for i,x in enumerate(lines(f),1):
  k=x['event']
  y=fields(x,'event time role commitSeq sessionId')
  if k=='role_request' and x['role']=='semantic_planner':
   y['payload']=fields(x['payload'],'trigger routes active_route_id known_evidence_ids next_route_id recent_evictions route_window_capacity previous_error')
   y['payload']['control_events']=list(x['payload'].get('control_events',{}))
   y['visible']={k:sorted(set(re.findall(r'\b[ER]\d+\b',json.dumps(v)))) for k,v in x['payload'].items()}
   y['abandon_in_prompt']='abandon_when' in x['system']
  elif k.startswith('completion_'):
   y.update(fields(x,'status reason plan replanned'))
  elif k in ('role_output_status','role_response') and x['role']=='semantic_planner': y=x
  elif k in ('semantic_route_evicted','semantic_plan_accepted','semantic_plan_failed','semantic_planner_unavailable','semantic_planner_started','semantic_planner_skipped','semantic_plan_cancelled'):y=x
  elif k in ('semantic_route_selected','semantic_route_switched','semantic_route_action','semantic_route_execution','tool_admitted','outcome','request_admitted','request_completed','semantic_route_observation'):
   y.update(fields(x,'name callId source from to semantic_validity route_id evidence_id complete executed tool success task_success check_status'))
   if x.get('role')=='semantic_planner':y.update(fields(x,'usage'))
  else:continue
  y['line']=i;r['events'].append(y)
 r['ledger']=[fields(x,'role event error step logical physical time uid task') for x in lines(d/'audit/host-ledger.jsonl') if x.get('role')=='semantic_planner']
 r['physical']=[fields(x,'event role logical physical uid task requested returned fingerprint snapshot version group endpoint request_id completion_id time started finished step http status error tokens charge usage reply_sha temperature') for x in lines(d/'physical.jsonl') if x.get('role')=='semantic_planner' or x.get('event')=='error']
 for p in ['interruption','official','audit/provider-stop','solved']:
  if (d/(p+'.json')).exists():
   z=json.loads((d/(p+'.json')).read_text())
   r[p]=fields(z,'job error hold retry stage at uid status reward resolved score task time reason type code finished result_status')
   r[p]['keys']=list(z)
print(base64.b64encode(gzip.compress(json.dumps(a,ensure_ascii=False).encode(),compresslevel=3)).decode())
