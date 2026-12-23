"""Read two SWE-Verified archives via SSH and export redacted terminal records only."""
import json, gzip,sys, subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[1]/'semantic-audit-20261218'))
from collect_tb import PROGRAM
common=PROGRAM.split('samples={}')[0]
routine=PROGRAM[PROGRAM.index('  isd=label'):PROGRAM.index('  versions=Counter()')]
routine=routine.replace("  for f in sorted(folder", """  turns={}; decision=0
  for event in events(live/'shared.jsonl'):
   if event['event']=='request' and event['role']=='solver':decision+=1
   if event['event']=='tool':turns[event['callId']]=decision or None
  for f in sorted(folder""").replace('cmd=clean(cmd),out=clean(out)','cmd=redact(cmd),out=redact(out),turn=turns.get(cid)')
program=common+r'''
def redact(s):
 x=clean(s)
 x=re.sub(r'(?i)(gh[pousr]_|github_pat_|xox[baprs]-|AKIA|sk-(?:proj-)?)[\w-]{10,}', '[redacted]', x)
 x=re.sub(r'(?i)((?:password|passwd|credential|access[_-]?token|api[_-]?key|secret[_-]?key|authorization)["\x27 ]*\s*[:=]\s*["\x27 ]*)[\w./+=:-]{5,}', r'\1[redacted]', x)
 x=re.sub(r'(?is)-----BEGIN [^\n]*PRIVATE KEY-----.*?-----END [^\n]*PRIVATE KEY-----','[redacted]',x)
 return x if len(x)<3200 else x[:1600]+'\n<...>\n'+x[-1500:]
T=[];skipped=[]
for d in sorted(b.glob('tb2-harbor-swe-verified*')):
 if not (d/'admissions.json').exists():continue
 p=read(d/'protocol.json')
 for r in read(d/'admissions.json')['rows']:
  if not (d/'jobs'/r['job']).is_dir():continue
  z=r.get('result') or {}
  if not (r['state']=='done' and z.get('engineering_clean') and z.get('reward') in (0,1)):
   skipped.append([d.name,r['job'],r['state']]);continue
  live,=(d/'jobs'/r['job']).glob('*/agent/live')
  trial=read(live.parent.parent/'result.json')
  task=r['task'];arm=r['arm'];label={'hld-new':'delta','recuris':'recuris'}[arm]
  assert task==trial['task_name'] and z['reward']==trial['verifier_result']['rewards']['reward']
  loaded=read(live/'loaded-candidate.json')
  source=p['source_trees'][arm]
  assert source[:12] in loaded['method']
  lock=read(d/'environment-locks'/(task+'.json'))
  ready=next(e for e in events(live/'shared.jsonl') if e['event']=='budget_ready')
  caps={k:ready[k] for k in ('requests','tools','seconds','estimatePeakCny')}
  route=[e for e in events(live/'route.jsonl') if e['event'] in ('request','request_shape') and e.get('model')]
  requested=Counter(e['model'] for e in route)
  settlement=live/'gpt-settlement.jsonl'
  shapes=sorted(set((e.get('temperature'),str(e.get('thinking')),e.get('max_tokens')) for e in route),key=str)
  gpt=Counter(str(e.get('model')) for e in events(settlement)) if settlement.is_file() else {}
  cap=read(d/'experiment.json')['per_run_cny']
  model=p['model']
  conf=dict(model=model,temperature=p.get('temperature'),thinking=p.get('thinking'),effort=p.get('reasoning_effort'),
            budget=caps,per_run_cny=cap,endpoint=p['endpoint'],revision=p['commit'],env=lock,
            checksum=trial['task_checksum'])
  meta=dict(task=task,method=label,version=source,loaded=loaded['method'],model=model,score=int(z['reward']),source=str(live),config=conf,
     requested=requested,settled_model=gpt,shape=shapes,started_at=trial['started_at'],finished_at=trial['finished_at'])
'''+routine+r'''
  meta.update(steps=arr,receipt_sha=hw.hexdigest(),n=len(arr),meter=len(tools),flags=flags,turns=decision)
  T.append(meta)
sys.stdout.buffer.write(gzip.compress(json.dumps(dict(traces=T,skipped=skipped),ensure_ascii=False).encode()))
'''
def pull(wz):
    host=['research-host-1'] if wz else ['surf3-new']
    ssh=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12','-J','jumpServer',*host,'python3 -B -']
    text=program.replace('/mnt/data3/surf3','/data/share/lizh639') if wz else program
    p=subprocess.run(ssh,input=text.encode(),stdout=subprocess.PIPE,timeout=400,check=True)
    obj=json.loads(gzip.decompress(p.stdout))
    print(host[-1],len(obj['traces']),len(obj['skipped']),len(p.stdout),flush=True)
    (here/('wz.json.gz' if wz else 'surf.json.gz')).write_bytes(p.stdout)
if __name__=='__main__':
    with ThreadPoolExecutor(2) as ex:
        list(ex.map(pull,[False,True]))
