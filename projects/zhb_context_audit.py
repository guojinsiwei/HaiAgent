from pathlib import Path
import json,collections,hashlib,statistics
r=Path('/data/share/lizh639/zh-b-fullgraph-reset-20261112/B/osworld_verified')
def read(p):
 try:return json.loads(p.read_text())
 except:return {}
def lines(p):
 if not p.exists():return []
 out=[]
 for s in p.read_text().splitlines():
  try:out.append(json.loads(s))
  except:pass
 return out
def sha(x):return hashlib.sha256(x.encode()).hexdigest()
def chars(x):return len(json.dumps(x,ensure_ascii=False))
roles=collections.defaultdict(collections.Counter);events=collections.Counter();outs=collections.defaultdict(collections.Counter);tasks=[];configs=[]
for ep in (r/'cases').glob('*/*/episode'):
 result=read(ep/'result.json')
 if result.get('status')!='completed' or result.get('error') or type(result.get('official_score')) not in (int,float):continue
 ledger=[x for x in lines(ep/'cost-ledger.jsonl') if x.get('status')=='settled'];ag=lines(ep/'agent.jsonl');tot=0
 for x in ledger:
  u=x.get('usage',{});c=roles[x['role']];c['calls']+=1;c['input']+=u.get('prompt_tokens',0);c['output']+=u.get('completion_tokens',0);c['cached']+=u.get('prompt_tokens_details',{}).get('cached_tokens',0);tot+=u.get('prompt_tokens',0)+u.get('completion_tokens',0)
 structured=[]
 for x in ag:
  event=x.get('event','');events[event]+=1
  if event=='role_output':
   role=x.get('role');stage=x.get('stage');o=x.get('output','')
   try:v=json.loads(o)
   except:v={}
   outs[str((role,stage))][str(v.get('decision',v.get('status',v.get('progress','other'))))]+=1
  if event=='structured_solver_input':structured.append(x)
 tasks.append({'task':ep.parent.name,'score':result['official_score'],'tokens':tot,'calls':len(ledger),'ep':str(ep),'structured_stats':structured})
 cfg=read(ep/'run-config.json');configs.append({k:cfg.get(k) for k in ['structured_context','task_memory_enabled','max_steps','history_type','diagnostic_crops']})
print('ROLES',json.dumps(roles));print('EVENTS',json.dumps(events));print('OUTPUT_DECISIONS',json.dumps(outs));print('CONFIGS',json.dumps(configs));print('TASKS',json.dumps(tasks))
ordered=sorted(tasks,key=lambda x:x['tokens']);success=[x for x in ordered if x['score']==1];fail=[x for x in ordered if x['score']!=1]
selected=success[:2]+success[-2:]+fail[-2:]
for t in selected:
 ep=Path(t['ep']);fps=sorted((ep/'main-workflow-traces').glob('F*/main-prefix.json'),key=lambda p:int(p.parent.name[1:]));indices=sorted(set([0,len(fps)//2,max(0,len(fps)-2),len(fps)-1])) if fps else []
 response_map={}
 for x in lines(ep/'model-responses.jsonl'):
  cs=x.get('choices') or [];msg=cs[0].get('message',{}).get('content','') if cs else ''
  if isinstance(msg,str):response_map[sha(msg)]=x.get('usage',{})
 for ix in indices:
  fp=fps[ix];prefix=read(fp)
  if not isinstance(prefix,list):continue
  for call in prefix:
   p=call.get('payload',{});text=[];ims=[];fields=[];rawtexts=[];stage=None;context=None
   for m in p.get('messages',[]):
    cs=m.get('content',[])
    if isinstance(cs,str):cs=[{'type':'text','text':cs}]
    for c in cs:
     if c.get('type')=='image_url':
      url=c.get('image_url',{}).get('url','');ims.append({'sha':sha(url),'bytes64':len(url)})
     elif c.get('type')=='text':
      v=c.get('text','');text.append({'role':m.get('role'),'chars':len(v),'sha':sha(v)});rawtexts.append(v)
      try:obj=json.loads(v)
      except:obj=None
      if isinstance(obj,dict):
       fields.append({k:chars(z) for k,z in obj.items()});context=obj;stage=obj.get('stage',stage)
   o=call.get('output','');u=response_map.get(sha(o),{})
   out={'task':t['task'],'score':t['score'],'frame':fp.parent.name,'role':call['role'],'stage':stage,'usage':u,'text':text,'images':ims,'fields':fields,'output_chars':len(o),'output_preview':o[:500]}
   if context:
    out['context_meta']={k:context.get(k) for k in ['frame_id','stage','context_management','memory_budget','diagnosis_required','route_feedback_required'] if k in context}
    out['list_counts']={k:len(v) for k,v in context.items() if isinstance(v,(list,dict))}
    out['field_hashes']={k:sha(json.dumps(v,ensure_ascii=False,sort_keys=True)) for k,v in context.items()}
   if not fields:out['text_preview']=[v[:250] for v in rawtexts]
   print('CALL',json.dumps(out),flush=True)
