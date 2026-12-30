from progress import B,read,get,lines,Counter
import json,sys,gzip,re
p=read(B/'design.json')
def take(x,k):return {j:x[j] for j in k.split()if j in x}
def write(obj):
 s=re.sub(r'(?i)sk-[\w-]{16,}|bearer\s+[\w.-]{12,}','[redacted]',json.dumps(obj,ensure_ascii=False))
 out.write((s+'\n').encode())
with gzip.GzipFile(fileobj=sys.stdout.buffer,mode='wb',compresslevel=2)as out:
 for k,n,a in p['jobs']:
  if a!='delta_v4':continue
  d=sorted((B/'runs'/k/str(n)/a).glob('attempt-*'))[-1]
  if not get(d/'official.json'):continue
  e=lines(next((d/'audit/device/kz').glob('*.jsonl')))
  calls=lines(d/'audit/dsh.jsonl')
  ax=0;idx={};it={}
  for x in calls:
   if x['type']=='tool_call':it[x['callId']]=x['tool']
   if x['type']!='tool_result':continue
   t=it[x['callId']]
   if t.startswith('kz_')or t in ('skill','exit_plan_mode')or re.search(r'"executed"\s*:\s*false',str(x.get('result',''))[:240]) or (x['status']=='error' and t in ('edit','write')):continue
   ax+=1;idx[x['callId']]=ax
  data=[];step=0;act=0;hits=0
  for x in e:
   t=x['event'];z={}
   if t=='request_completed'and x['role']=='solver':step+=1
   if t=='gate' and x.get('callId') in idx:act=max(act,idx[x['callId']]);hits+=1
   if t in ('semantic_route_switched','semantic_route_selected'):
    z=take(x,'from to reason contrast trigger revision')
   elif t=='monitor_review':z=take(x['review'],'verdict reason action recommendation')
   elif t=='completion_advisory':z=take(x,'reason steered focus')
   elif t=='completion_intent':z=dict(tag=True)
   elif t=='role_output_status':z=take(x,'role status completed')
   elif t=='semantic_route_execution':z=take(x,'kind evidence_id repeat successive_reads')
   elif t=='critic_review':
    v=x.get('verdict')or {}
    z=dict(accepted=x.get('accepted'),verdict=take(v,'decision reason summary findings issues'),commands=[str(r.get('command',''))[:420]for r in x.get('receipts',[])])
   elif t=='completion_review':
    z=dict(critic=take(x.get('critic')or {},'decision reason'),completion=take(x.get('completion')or {},'decision reason'))
   elif t=='semantic_plan_failed':z=take(x,'error reason')
   if z:data.append(dict(event=t,step=step,near_action=act,time=x['time'],**z))
  write(dict(task=get(d/'solved.json')['task'],n=n,steps=step,actions=ax,gate_distinct=hits,events=data))
