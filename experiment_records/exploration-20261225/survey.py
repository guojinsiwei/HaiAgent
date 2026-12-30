"""Read public solver receipts only. No scorer internals, provider bodies or API calls."""
from pathlib import Path as P
import json,collections as co,sys,hashlib,gzip,re,datetime
def read(p):return json.loads(p.read_bytes()) if p.is_file() else {}
def lines(f):return [json.loads(x) for x in f.read_bytes().splitlines(keepends=True) if x.endswith(b'\n')] if f.is_file() else []
def digest(x):return hashlib.sha256(x).hexdigest()
def scrub(s):
 return re.sub(r'(?i)sk-[\w-]{16,}|bearer\s+[\w.-]{12,}', '[redacted]',s)
def clip(s,lim):return s if len(s)<=lim else s[:lim//2]+' … '+s[-lim//2:]
def dump(x):out.write((scrub(json.dumps(x,ensure_ascii=False))+'\n').encode())
def process(root,group):
 d=P(root);plan=read(d/'design.json')
 assert plan['turns']==200 and plan['cfg']['model']=='deepseek-flash'
 points={p['id']:p for p in plan['points']}
 for k,p in points.items():
  task=p['task'];t=task.split('-')[-1]
  if group=='orig' and t in ('4687','6599'):continue
  if group=='gym':pre=p['records']
  else:
   f=d/'points'/k/'prefix.json'
   if not f.is_file():f=P('dsh-v4-rs200-official-20261223-r2')/'points'/k/'prefix.json'
   pre=read(f).get('prefix',[])
   if not pre:
    for e in lines(P(p['source'])):
     if e.get('type')=='tool':
      pre.append(dict(command=e['command'],result=dict(output=e['output'])))
      if e['index']==p['cut']:break
   assert pre
  prefix=[]
  for z in pre:
   if group=='gym':prefix.append([z['tool'],z['input'],clip(str(z['result']),1800)])
   else:prefix.append(['bash',dict(command=z['command']),clip(z['result']['output'],1800)])
  dump(dict(task=task,group=group,k=k,pre=prefix,goal=p.get('instruction','') if group=='gym' else '',plan=plan['id']))
 for k,n,a in plan['jobs']:
  pt=points[k];task=pt['task'];t=task.split('-')[-1]
  if group=='orig' and t in ('4687','6599') or group in ('orig','clean') and a=='high':continue
  if group=='hot' and a!='high':continue
  assert plan['temperature'][a]==(1.3 if a=='high' else 1.2)
  ds=sorted((d/'runs'/k/str(n)/a).glob('attempt-*'))
  if not ds:continue
  r=ds[-1];g=read(r/'official.json');sol=read(r/'solved.json')
  if not g and group!='gym':continue
  if (r/'interruption.json').exists() or (r/'assessment-error.json').exists():continue
  if g:
   assert g['plan']==plan['id'] and [g['point'],g['repeat'],g['arm']]==[k,n,a]
   patch=r/('scratch/model.patch' if group=='gym' else 'workspace.diff')
   assert digest(patch.read_bytes())==g['patch_sha256']
   if group=='extra' and t=='4661':
    fix=read(d/'maintenance-2257/regrade-4661'/'-'.join(r.parts[-3:])/'corrected.json')
    assert fix['accepted'] and fix['original_grade_id']==g['grade_id'] and g['patch_sha256']==fix['grade']['patch_sha256']
    g.update(fix['grade'])
  aud=r/'audit';ident=read(aud/'device/identity.json')
  if not ident:continue
  ev=[];raw=co.Counter();ledger=lines(r/'physical.jsonl');models=co.Counter()
  for x in ledger:
   if x.get('posted'):
    models[tuple(x.get(k) for k in ('endpoint','requested','returned','version','snapshot','fingerprint'))]+=1
    assert x['temperature']==(plan['temperature'][a] if x['role']=='solver' else .3)
  calls={}
  for x in lines(aud/'dsh.jsonl'):
   if x['type']=='tool_call':calls[x['callId']]=x
   if x['type']!='tool_result':continue
   c=calls[x['callId']];tool=c['tool'];cmd=c['input'];res=str(x.get('result',''));raw[tool]+=1
   if tool.startswith('kz_') or tool in ('skill','exit_plan_mode') or not isinstance(cmd,dict):continue
   if re.search(r'"executed"\s*:\s*false',res[:190]) or (x['status']=='error' and tool in ('edit','write')):continue
   cmd={k:v for k,v in cmd.items() if k!='description'}
   norm=re.sub(r'(?m)(?:\[stderr\]\s*)?KZ_PIPESTATUS_V1:[0-9a-f]{32}:[^\r\n]*','',res).strip()
   cr=digest(json.dumps([tool,cmd,norm],sort_keys=True).encode())
   ev.append([tool,cmd,x['status'],clip(norm,4500 if tool=='bash' else 600),cr])
  uid=digest(('blind25|'+str(r)).encode())[:8]
  dump(dict(blind=uid,task=task,group=group,n=n,arm=a,k=k,audit_path=str(r),attempt=len(ds),actions=ev,tools=raw,
   obs=ident['observations'],score=g.get('score'),submitted=bool(sol),tests=g.get('tests'),models=[[*key,n] for key,n in models.items()]))
with gzip.GzipFile(fileobj=sys.stdout.buffer,mode='wb',compresslevel=3) as out:
 for name,group in [('dsh-v4-rs200-official-20261223-r2','orig'),('swe-verified-r2-clean60-20261224','clean'),('swe-verified-r2-high13-20261224','hot'),('swe-verified-r2-extra5-20261224','extra'),('gym-fork20-20261225','gym')]:
  if 'GYMONLY' in globals() and group!='gym':continue
  process(name,group)
  if group=='clean':process('swe-verified-r2-clean60-t14-20261224','clean')
 dump(dict(at=datetime.datetime.now().astimezone().isoformat()))
