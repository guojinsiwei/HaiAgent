"""Read-only extraction. No private tests, API credentials or grader sources."""
from progress import B,read,get,lines,Counter,sha
import hashlib,sys,re,json,gzip
def clip(s,n):
 return s if len(s)<=n else s[:n//2]+' ... '+s[-n//2:]
def scrub(s):
 return re.sub(r'(?i)sk-[\w-]{16,}|bearer\s+[\w.-]{12,}', '[redacted]',s)
def emit(d):out.write((scrub(json.dumps(d,ensure_ascii=False))+'\n').encode('utf8'))
def pick(d,fields):return {k:d.get(k) for k in fields.split()}
p=read(B/'design.json');proof=read(B/'verified.json')
assert p['id']=='036bf6fe566f69ef80c3bd8eb50a98d996d64d7c5af1a21c23945ab965fb462b'
with gzip.GzipFile(fileobj=sys.stdout.buffer,mode='wb',compresslevel=2) as out:
 for q in p['points']:
  emit(dict(task=q['task'],pre=[[z['tool'],z['input'],clip(str(z['result']),900)]for z in q['records']],goal=q.get('instruction',''),k=q['id']))
 for k,n,a in p['jobs']:
  paths=sorted((B/'runs'/k/str(n)/a).glob('attempt-*'))
  f=paths[-1]; g=get(f/'official.json');sol=get(f/'solved.json');aud=f/'audit'
  ident=get(aud/'device/identity.json')
  if not g:continue
  assert g['plan']==p['id'] and [g['point'],g['repeat'],g['arm']]==[k,n,a] and ident['observations']==proof['observations'][k]
  assert g['patch_sha256']==sha((f/'scratch/model.patch').read_bytes()) and g['report_sha256']==sha((f/'scratch/report.json').read_bytes())
  ledger=[];versions=Counter()
  for r in lines(f/'physical.jsonl'):
   if not r.get('posted'):continue
   assert r['done'] and not r.get('unknown') and r['temperature']==(p['temperature'][a] if r['role']=='solver' else .3)
   versions[tuple(r.get(j)for j in ('endpoint','requested','returned','version','snapshot','fingerprint'))]+=1
   u=r['usage']or {}
   ledger.append([r['role'],r['step'],r['tokens'],u.get('prompt_tokens',0),u.get('completion_tokens',0),u.get('prompt_cache_hit_tokens',0),r.get('finish_reason'),r.get('retry'),r.get('event'),r.get('toolnames')])
  calls={};actions=[];raw=[];end=''
  for x in lines(aud/'dsh.jsonl'):
   if x['type']=='tool_call':calls[x['callId']]=x
   if x['type']=='final':end=clip(str(x.get('text','')),650)
   if x['type']!='tool_result':continue
   c=calls[x['callId']];t=c['tool'];i=c['input'];o=str(x.get('result',''))
   if not isinstance(i,dict):i={}
   i={k1:v for k1,v in i.items()if k1!='description'}
   o=re.sub(r'(?m)(?:\[stderr\]\s*)?KZ_PIPESTATUS_V1:[0-9a-f]{32}:[^\r\n]*','',o).strip()
   h=sha(json.dumps([t,i,o],sort_keys=True).encode())
   blocked=bool(re.search(r'"executed"\s*:\s*false',o[:240]))
   hidden=t.startswith('kz_')or t in ('skill','exit_plan_mode')or blocked or (x['status']=='error' and t in ('edit','write'))
   e=[t,i,x['status'],clip(o,2700 if t=='bash' or hidden else 360),h]
   if hidden:raw.append([len(actions),*e])
   else:actions.append(e)
  patch=(f/'scratch/model.patch').read_text(errors='replace')
  emit(dict(task=sol['task'],arm=a,n=n,k=k,score=g['score'],attempt=len(paths),audit_path=str(f.relative_to(B)),models=[[*key,cnt] for key,cnt in versions.items()],ledger=ledger,tools=len(lines(aud/'device/tools.jsonl')),sol=pick(sol,'tokens turns seconds status exit limit roles'),obs=ident['observations'],tests=g['tests'],hash=g['patch_sha256'],files=re.findall(r'(?m)^diff --git a/(.*?) b/',patch),patch=clip(patch,20000),size=len(patch),actions=actions,raw=raw,final=end))
