"""Fetch only sanitized TB2 observations and experiment metadata. No model execution."""
import sys, json, subprocess, gzip
from pathlib import Path
from collections import Counter

out=Path(__file__).resolve().parent
program=r'''
import json,hashlib,re,sys,gzip,collections
from pathlib import Path
B=Path(BASE)
def read(p):return json.loads(p.read_bytes())
def ev(f):return [json.loads(x) for x in f.read_bytes().splitlines() if x.strip()] if f.is_file() else []
def clean(x):
 x=str(x or '')
 x=re.sub(r'(?:AKIA|ASIA)[A-Z0-9]{16}', '[aws-fixture]', x)
 x=re.sub(r'gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}', '[github-fixture]', x)
 x=re.sub(r'hf_[A-Za-z0-9]{20,}', '[hf-fixture]', x)
 x=re.sub(r'\$[156]\$[.\w/]{1,32}\$[a-zA-Z0-9./]{20,}', '[fixture-hash]', x)
 x=re.sub(r'(?i)(Bearer\s+|sk-)[A-Za-z0-9._\-]{8,}', '[redacted]',x)
 x=re.sub(r'(?i)\b(api[_-]?key|password|authorization|passwd|token|secret[_-]?key|access[_-]?key)\s*[=:]\s*[\x22\x27]?[^\s,;]+',r'\1=[redacted]',x)
 x=re.sub(r'(?i)https?://[^/\s:@]+:[^/\s@]+@','https://[redacted]@',x)
 x=re.sub(r'(?s)-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----','[redacted]',x)
 x=re.sub(r'[A-Za-z0-9+/=_-]{120,}','[binary]',x)
 x=re.sub(r'(?i)\b(kz-|kz_|recuris|delta2|dsh-|hld-)[A-Za-z0-9_\-]*','agent',x)
 return x if len(x)<5000 else x[:2700]+'\n<…>\n'+x[-2050:]
def collect(d,p,r):
 method={'hld-new':'delta','recuris':'recuris'}[r['arm']]
 isd=method=='delta'
 live,=(d/'jobs'/r['job']).glob('*/agent/live')
 task=r['task']
 trial=read(live.parent.parent/'result.json')
 assert trial['task_name']==task and trial['verifier_result']['rewards']['reward']==r['result']['reward'],'grade'
 variant=read(live/'loaded-candidate.json')['method']
 assert ('5e342ae55aae' if isd else '64b623381cde') in variant,'variant'
 hist=ev(live/'shared.jsonl')
 lim=next(x for x in hist if x['event']=='budget_ready')
 budget={k:lim.get(k) for k in ('requests','tools','seconds','estimatePeakCny')}
 config={k:p.get(k) for k in ('model','endpoint','reasoning_effort','thinking','temperature','provider_group','provider_billed_output_reservation_tokens')}
 config.update(limits=budget,wall=p['budget'].get('server_solver_seconds'))
 calls={e['callId']:e for e in ev(live/'dsh.jsonl') if e.get('type')=='tool_call'}
 t=0
 tools={}
 for e in hist:
  if e['event']=='request' and e['role']=='solver':t+=1
  if e['event']=='tool':tools[e['callId']]=(e['number'],t or None)
 folder=next((live/'kz').glob('*-evidence')) if isd else live/'recuris'
 steps={}
 for f in sorted(folder.glob('E[0-9]*.json'),key=lambda f:int(f.stem[1:])):
  e=read(f)['evidence' if isd else 'receipt']
  cid=e.get('callId' if isd else 'call_id')
  tool=e.get('tool')
  if not isd and e.get('synthetic'):continue
  if isd and not e.get('executed',True):continue
  if tool not in ('bash','read','write','edit','glob','grep','read_image','job_list','job_output'):continue
  a=e.get('arguments') or calls.get(cid,{}).get('input') or {}
  cmd=a.get('command') or e.get('command') or json.dumps({k:v for k,v in a.items() if k not in ('description','timeoutMs')},ensure_ascii=False)
  if tool!='bash' and a:cmd=tool+' '+json.dumps({k:v for k,v in a.items() if k not in ('description','timeoutMs')},ensure_ascii=False)
  result=(str(e.get('stdout',''))+'\n'+str(e.get('stderr',''))).strip() if isd else e.get('output','')
  if task=='sanitize-git-repo':
   fixture=r'(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{40}(?![A-Za-z0-9+/])'
   cmd=re.sub(fixture,'[fixture-value]',cmd)
   result=re.sub(fixture,'[fixture-value]',result)
  n,turn=tools.get(cid,(int(f.stem[1:]),None))
  steps[cid or f.stem]=dict(meter=n,ref=f.stem,cmd=clean(cmd),out=clean(result),turn=turn,exit=e.get('exitCode' if isd else 'exit_code'),complete=e.get('complete' if isd else 'completed',True),tool=tool)
 arr=sorted(steps.values(),key=lambda x:x['meter'])
 for i,e in enumerate(arr,1):e['n']=i
 prov=ev(live/'provider-events.jsonl')
 req=[x for x in prov if x['event']=='request']
 physical=collections.Counter((x.get('requested_model'),x.get('endpoint')) for x in req)
 identity=collections.Counter(tuple(x.get(k) for k in ('returned_model','model_version','model_snapshot','system_fingerprint')) for x in prov if x['event']=='llm_identity')
 if not req:
  physical=collections.Counter((x.get('model'),None) for x in ev(live/'route.jsonl') if x.get('model'))
  identity=collections.Counter((x.get('model'),None,None,None) for x in ev(live/'gpt-settlement.jsonl'))
 inst=clean((d/'dependencies/official/tasks'/task/'instruction.md').read_text())
 return dict(benchmark='TB2.0',task=task,source=str(live),batch=d.name,version=variant,method=method,score=r['result']['reward'],
   model=p['model'],config=config,checksum=trial['task_checksum'],started=r.get('admitted_utc'),status=r['result'].get('usage_status'),
   requested=[[*k,v] for k,v in physical.items()],returned=[[*k,v] for k,v in identity.items()],steps=arr,instruction=inst)
rows=[];reject=[]
for d in sorted(B.glob('tb2-*')):
 if not d.is_dir() or 'swe' in d.name or 'delta2' in d.name or not (d/'admissions.json').exists() or not (d/'protocol.json').exists():continue
 p=read(d/'protocol.json')
 if p.get('model') not in ('deepseek-flash','gpt-6.1-sol'):continue
 for r in read(d/'admissions.json').get('rows',[]):
  if r.get('arm') not in ('hld-new','recuris'):continue
  if r.get('state')!='done' or not r.get('result',{}).get('engineering_clean') or r.get('result',{}).get('reward') not in (0,1):
   reject.append([d.name,r.get('task'),r.get('arm'),r.get('state')]);continue
  try:rows.append(collect(d,p,r))
  except Exception as e:reject.append([d.name,r.get('task'),r.get('arm'),type(e).__name__+':'+str(e)[:140]])
sys.stdout.buffer.write(gzip.compress(json.dumps(dict(rows=rows,rejected=reject),ensure_ascii=False).encode(),compresslevel=3))
'''
def fetch(server):
    wz=server=='wz7'
    ssh=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12','-J','jumpServer']
    ssh+=['research-host-1'] if wz else ['surf3-new']
    base='/data/share/lizh639' if wz else '/mnt/data3/surf3'
    payload=subprocess.run(ssh+['python3 -B -'],input=program.replace('BASE',repr(base)).encode(),stdout=subprocess.PIPE,check=True,timeout=260).stdout
    obj=json.loads(gzip.decompress(payload))
    print(server,len(obj['rows']),Counter(r[-1].split(':')[0] for r in obj['rejected']),flush=True)
    (out/(server+'.json.gz')).write_bytes(payload)
if __name__=='__main__':
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(fetch,sys.argv[1:] or ['surf3','wz7']))
