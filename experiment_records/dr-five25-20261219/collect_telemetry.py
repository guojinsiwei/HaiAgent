import json,pathlib,collections,re,os
p=pathlib.Path('dr-five25-20261219/five')
d=json.loads((p/'checked.json').read_text())
def rows(file):
 return [json.loads(b) for b in file.read_bytes().splitlines(True) if b.endswith(b'\n') and b.strip()] if file.exists() else []
def load(f):return json.loads(f.read_bytes()) if f.exists() else {}
def jobs():
 for j in d['jobs']:
  a=p/'runs'/j['job']/'parent/audit'
  yield j['row']['task'][:50],j['label'],a

import hashlib,datetime
def sha(z):return hashlib.sha256(str(z).encode()).hexdigest()[:16]
pack=[]
for t,l,a in jobs():
 r=rows(a/'provider-events.jsonl')
 req={x['lease']:x for x in r if x['event']=='request'}
 ss={x['lease']:x for x in r if x['event']=='settlement_accepted'}
 ids={x['lease']:x for x in r if x['event']=='llm_identity'}
 q=load(a/'official.json').get('score')
 if q!=None:
  assert q==load(a.parent.parent/'outcome.json')['score'] and req.keys()==ss.keys()==ids.keys()
  assert load(a/'pair-transport.json')['tokens']==sum(s['tokens'] for s in ss.values())
 seq=[]
 for k,x in req.items():
  if k not in ss:continue
  u=ss[k]['usage']
  assert sum(u.values())==ss[k]['tokens'] and x['requested_model']==ids[k]['returned_model']=='gpt-6.2-sol'
  seq.append([x['time'],x['role'],u['input_tokens'],u['cache_read_input_tokens'],u['output_tokens'],u['cache_creation_input_tokens'],x['attempt']])
 z=rows(a/'dsh.jsonl')
 tools=[];events=[];out=[]
 lineset=set();rsame=rlines=rrall=rparsed=0;readmeta={};byid={}
 for x in z:
  if x.get('type')=='tool_call':byid[x['callId']]=x
  if x.get('type')!='tool_result':continue
  u=byid.get(x['callId'],{})
  if u.get('tool')!='read':continue
  text=str(x.get('result',''))
  path=re.search(r'<path>(.*?)</path>',text)
  pts=re.findall(r'^(\d+): ?(.*)$',text,flags=re.M)
  if not path or not pts:continue
  kk={(path.group(1),n,line) for n,line in pts}
  repeat=len(kk & lineset)
  rparsed+=1;rlines+=len(kk);rsame+=repeat;rrall+=int(kk<=lineset)
  readmeta[sha(x['callId'])]=[len(kk),repeat]
  lineset.update(kk)

 for x in z:
  if x['type']=='tool_call':
   s=x.get('input',{})
   tools.append([x['tool'],sha(s),len(str(s)),sha(x.get('callId')),sha(str(s.get('file_path','')).replace('/app/','').replace('/testbed/','')) if x['tool']=='read' else None])
  if x['type']=='tool_result':out.append([sha(x.get('callId')),len(str(x.get('result'))),x.get('status')])
  if x['type']=='status' and x.get('phase')=='step_end':
   u=x.get('usage',{});events.append([len(tools),u.get('totalTokens',0)])
 kz=rows(next((a/'kz').glob('*.jsonl'))) if l=='delta' else []
 extra=[]
 for x in kz:
  e=x['event'];y=None
  if e=='outcome':
   w=x['evidence'];y=[w.get(k) for k in ['tool','category','executed','checkStatus','failureObserved','id']]+[sha(w.get('command')),len(str(w.get('stdout',''))),w.get('displayPartial')]
  elif e=='history_read':y=[x.get('id'),x.get('offset')]
  elif e=='monitor_review':y=x['review'].get('verdict')
  elif e=='critic_review':y=[x.get('accepted'),(x.get('verdict') or {}).get('decision')]
  elif e=='completion_review':y=x['critic'].get('decision')
  elif e=='gate':y=x['decision'].get('allowed')
  elif e=='semantic_route_switched':y=[x['from'],x['to'],x['trigger']['kind']]
  elif e=='role_output_status':y=[x['role'],x['status']]
  elif e in ('completion_advisory','completion_review_deferred','completion_advisory_unchanged'):y=x.get('reason')
  elif e=='request_completed':y=x['role']
  elif e in ('context_refreshed','tool_admitted','request_admitted','semantic_memory_action_association','semantic_route_observation','pre_step_context_update','semantic_route_action','role_request','role_response'):continue
  extra.append([datetime.datetime.fromisoformat(x['time'].replace('Z','+00:00')).timestamp(),e,y])
 b=load(a/'benchmark-receipt.json')
 rec=rows(a/'recuris/events.jsonl')
 info=load(a/'pair-identity.json')
 pack.append(dict(t=t,l=l,job=a.parent.parent.name,score=q,linecheck=[rparsed,rlines,rsame,rrall],readmeta=readmeta,tools=tools,results=out,steps=events,req=seq,kz=extra,rc=collections.Counter(x['event'] for x in rec),end=[x.get('reason') for x in z if x.get('phase')=='turn_end'][-1:],f2p=b.get('f2p'),pt=b.get('p2p'),source=info['source'],events=collections.Counter(x['event'] for x in r)))
print(json.dumps(pack,separators=(',',':')))
