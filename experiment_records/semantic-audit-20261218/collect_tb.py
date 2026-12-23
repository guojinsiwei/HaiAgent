"""Read historical native receipts and register paired TB2 samples. No model calls."""
from pathlib import Path
import sys, subprocess, json, gzip, hashlib
OUT=Path(__file__).resolve().parent/'tb2'
PROGRAM=r"""
from pathlib import Path
from collections import Counter
import json, hashlib, gzip, sys, re
b=Path('/mnt/data3/surf3')
def read(p):return json.loads(p.read_bytes())
def sha(v):return hashlib.sha256(v).hexdigest()
def events(f):return (json.loads(l) for l in f.read_bytes().splitlines() if l.strip())
def clean(x):
 x=str(x or '')
 x=re.sub(r'(?i)(Bearer\s+|sk-)[A-Za-z0-9._\-]{10,}', '[redacted]',x)
 x=re.sub(r'(?i)(\b(?:api_key|password|authorization|passwd|secret_key)\s*[=:]\s*)[^\s,;]+',r'\1[redacted]',x)
 x=re.sub(r'(?i)https?://[^/\s:@]+:[^/\s@]+@','https://[redacted]@',x)
 x=re.sub(r'[A-Za-z0-9+/=]{125,}','[binary]',x)
 x=re.sub(r'(?i)\b(kz-|kz_|recuris|delta2|dsh-|hld-)[A-Za-z0-9_\-]*','agent',x)
 return x if len(x)<10000 else x[:6200]+'\n<…>\n'+x[-3500:]
samples={};excluded=[];tasks={}
for d in (b/'tb2-gpt62sol-paired30-20261211-r2',b/'tb2-gpt62sol-final8-20261211'):
 for r in read(d/'admissions.json')['rows']:
  if r['state']!='done':continue
  arm=r['arm'];task=r['task']
  assert arm in ('hld-new','recuris')
  assert r['result']['engineering_clean'] and r['result']['reward'] in (0,1)
  live,=(d/'jobs'/r['job']).glob('*/agent/live')
  trial=read(live.parent.parent/'result.json')
  assert trial['task_name']==task and trial['verifier_result']['rewards']['reward']==r['result']['reward']
  label='delta' if arm=='hld-new' else 'recuris'
  assert label not in samples.setdefault(task,{})
  samples[task][label]=(d,live,trial['task_checksum'],int(r['result']['reward']))
allrows=[];manifest=[];master={}
for task,both in samples.items():
 if len(both)!=2:
  excluded.append(task);continue
 assert len({val[2] for val in both.values()})==1
 for label,(d,live,checksum,score) in both.items():
  inst=(d/'dependencies/official/tasks'/task/'instruction.md').read_text()
  if task in tasks:assert tasks[task]==inst
  tasks[task]=inst
  isd=label=='delta'
  folder=next((live/'kz').glob('*-evidence')) if isd else live/'recuris'
  tools={e['callId']:e for e in events(live/'shared.jsonl') if e['event']=='tool'}
  calls={e['callId']:e for e in events(live/'dsh.jsonl') if e['type']=='tool_call'}
  flags=Counter();rows={};hw=hashlib.sha256()
  for f in sorted(folder.glob('E[0-9]*.json'),key=lambda f:int(f.stem[1:])):
   raw=f.read_bytes();hw.update(raw)
   obj=json.loads(raw); e=obj['evidence' if isd else 'receipt'];cid=e.get('callId' if isd else 'call_id')
   tool=e.get('tool');a=e.get('arguments') or calls.get(cid,{}).get('input') or {}
   if not isd and e.get('kind')=='verification':flags['verifier']+=1
   if not isd and e.get('synthetic'):flags['synthetic']+=1;continue
   if isd and not e.get('executed',True):flags['not_executed']+=1;continue
   if tool not in ('bash','read','write','edit','glob','grep','read_image','job_list','job_output'):
    flags['skip_'+str(tool)]+=1;continue
   if not cid or cid not in tools:flags['not_in_meter']+=1
   cmd=a.get('command') or e.get('command') or json.dumps({k:v for k,v in a.items() if k not in ('description','timeoutMs')},ensure_ascii=False)
   if tool!='bash' and a:
    cmd=tool+' '+json.dumps({k:v for k,v in a.items() if k not in ('description','timeoutMs')},ensure_ascii=False)
   out=(str(e.get('stdout',''))+'\n'+str(e.get('stderr',''))).strip() if isd else e.get('output','')
   code=e.get('exitCode' if isd else 'exit_code')
   complete=e.get('complete' if isd else 'completed',True)
   if not complete:flags['incomplete']+=1
   if cid in rows:flags['multiple_receipts']+=1
   if e.get('jobStage'):flags['stage_'+str(e['jobStage'])]+=1
   rows[cid]=dict(n=tools.get(cid,{}).get('number',int(f.stem[1:])),ref=f.stem,cmd=clean(cmd),out=clean(out),exit=code,complete=complete,tool=tool)
  for cid,ev in tools.items():
   if cid not in rows:flags['meteronly_'+ev['name']]+=1
  arr=sorted(rows.values(),key=lambda a:a['n'])
  assert len(set(x['n'] for x in arr))==len(arr)
  for i,v in enumerate(arr,1):v['meter']=v['n'];v['n']=i
  versions=Counter();physical=Counter();success=Counter();req={};settled=set()
  for e in events(live/'provider-events.jsonl'):
   lease=e.get('lease')
   if e['event']=='request':
    req[lease]=e['role'];physical[e['requested_model']]+=1
   if e['event']=='llm_identity':
    versions[(req[lease],e.get('returned_model'),e.get('model_version'),e.get('model_snapshot'),e.get('system_fingerprint'))]+=1
   if e['event']=='settlement_accepted':settled.add(lease)
  assert set(req)==settled
  method=read(live/'loaded-candidate.json')['method']
  assert ('5e342ae55aae' if isd else '64b623381cde') in method
  info=dict(method=label,task=task,trial=str(live.relative_to(b)),version=method,checksum=checksum,receipt_sha=hw.hexdigest(),
      n=len(arr),meter=len(tools),flags=flags,requested=physical,identities=[[*k,v] for k,v in versions.items()],score=score)
  manifest.append(info)
  allrows.append(dict(method=label,task=task,steps=arr))
sys.stdout.buffer.write(gzip.compress(json.dumps(dict(tasks=tasks,rows=allrows,manifest=manifest,excluded=excluded),ensure_ascii=False).encode()))
"""
if __name__=='__main__':
    ssh=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12','-J','jumpServer','surf3-new','python3 -B -']
    result=subprocess.run(ssh,input=PROGRAM.encode(),stdout=subprocess.PIPE,timeout=180,check=True)
    data=json.loads(gzip.decompress(result.stdout))
    assert len(data['rows'])==58
    from collections import Counter
    for k,f in [('tasks','tasks.json'),('manifest','manifest.json'),('rows','traces.jsonl')]:
        c=data[k]
        (OUT/f).write_text(('\n'.join(json.dumps(x,ensure_ascii=False) for x in c) if k=='rows' else json.dumps(c,ensure_ascii=False,indent=2))+'\n',encoding='utf8')
    for method in ('delta','recuris'):
        s=[r for r in data['manifest'] if r['method']==method]
        print(method,len(s),sum(r['n'] for r in s),sum((Counter(r['flags']) for r in s),Counter()))
    print('unpaired',data['excluded'])
