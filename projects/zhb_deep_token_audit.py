from pathlib import Path
import json,collections,hashlib,re
r=Path('/data/share/lizh639/zh-b-fullgraph-reset-20261112/B/osworld_verified')
def read(p):
 try:return json.loads(p.read_text())
 except:return {}
def lines(raw):
 out=[]
 for s in raw.splitlines():
  try:out.append(json.loads(s))
  except:pass
 return out
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
def objtext(s):
 try:v=json.loads(s)
 except:
  pos=s.find('{"task_id"')
  if pos<0:return None
  try:v=json.loads(s[pos:])
  except:return None
 return v if isinstance(v,dict) else None
allrows=[];reasons=collections.Counter();source={}
release=Path('/data/share/lizh639/zh-fullgraph-paired-20261111/releases/v5-b-audit-20261112/source/yz_source')
for name in ['src/controller.mjs','src/gui-context.mjs','src/visual-evidence.mjs','python/suz_agent.py','python/structured_input.py']:
 source[name]=hashlib.sha256((release/name).read_bytes()).hexdigest()
print('SOURCE_HASHES',json.dumps(source),flush=True)
for ep in (r/'cases').glob('*/*/episode'):
 result=read(ep/'result.json')
 if result.get('status')!='completed' or result.get('error') or type(result.get('official_score')) not in (int,float):continue
 ledgerraw=(ep/'cost-ledger.jsonl').read_bytes();ledger=[x for x in lines(ledgerraw) if x.get('status')=='settled']
 for e in lines((ep/'agent.jsonl').read_text()):
  if e.get('event') in ['role_protocol_rejected','solver_protocol_rejected']:reasons[(e.get('event'),e.get('role'),e.get('reason',''))]+=1
 fps=sorted((ep/'main-workflow-traces').glob('F*/main-prefix.json'),key=lambda p:int(p.parent.name[1:]))
 for fp in fps:
  calls=read(fp);status=read(fp.parent/'trace-status.json');length=status.get('source_ledgers',{}).get('cost-ledger.jsonl',{}).get('bytes')
  if not isinstance(calls,list):continue
  settled=[x for x in lines(ledgerraw[:length]) if x.get('status')=='settled'] if length else []
  match=settled[-len(calls):] if calls else []
  matched=len(match)==len(calls) and all(c['role']==x['role'] for c,x in zip(calls,match))
  for index,c in enumerate(calls):
   p=c['payload'];textchars=systemchars=0;imagehash=[];context=None;fields={};fieldhash={};messages=p.get('messages',[])
   for m in messages:
    content=m.get('content',[])
    if isinstance(content,str):content=[{'type':'text','text':content}]
    for z in content:
     if z.get('type')=='image_url':imagehash.append(sha(z['image_url']['url']))
     elif z.get('type')=='text':
      s=z.get('text','');textchars+=len(s)
      if m.get('role')=='system':systemchars+=len(s)
      v=objtext(s)
      if v and 'task_id' in v:
       context=v;fields={k:len(json.dumps(value,ensure_ascii=False)) for k,value in v.items()};fieldhash={k:sha(json.dumps(value,ensure_ascii=False,sort_keys=True)) for k,value in v.items()}
   u=match[index].get('usage',{}) if matched else {}
   repair=len(messages)>2 and any(m.get('role')=='assistant' for m in messages)
   output=c.get('output','');clean=re.sub(r'^```(?:json)?\s*|\s*```$','',output.strip());val={}
   try:val=json.loads(clean)
   except:pass
   out={'task':ep.parent.name,'score':result['official_score'],'frame':fp.parent.name,'role':c['role'],'stage':context.get('stage') if context else None,'input':u.get('prompt_tokens'),'output':u.get('completion_tokens'),'cached':u.get('prompt_tokens_details',{}).get('cached_tokens',0),'matched':matched,'text_chars':textchars,'system_chars':systemchars,'images':len(imagehash),'unique_images':len(set(imagehash)),'image_hashes':imagehash,'repair':repair,'fields':fields,'field_hashes':fieldhash,'output_chars':len(output),'verdict':val.get('verdict') if isinstance(val,dict) else None,'decision':val.get('decision') if isinstance(val,dict) else None}
   if context:
    out['management']=context.get('context_management');out['evidence_ids']=list((context.get('evidence') or {}).keys());out['visual_frames']=[f.get('id') for f in (context.get('visual') or {}).get('frames',[])];out['retained_routes']=len(context.get('retained_routes') or []);out['active_route']=((context.get('planner') or {}).get('active_route') or {}).get('id')
    # Count exact identical strings occurring more than once across nested context fields.
    leaves=collections.Counter()
    def walk(v):
     if isinstance(v,str) and len(v)>=80:leaves[v]+=1
     elif isinstance(v,dict):
      for a in v.values():walk(a)
     elif isinstance(v,list):
      for a in v:walk(a)
    walk(context);out['duplicate_long_string_chars']=sum(len(s)*(n-1) for s,n in leaves.items() if n>1)
   print('CALL',json.dumps(out),flush=True)
 print('TASK_DONE',ep.parent.name,len(ledger),flush=True)
print('REJECTIONS',json.dumps([[list(k),v] for k,v in reasons.most_common()]),flush=True)
