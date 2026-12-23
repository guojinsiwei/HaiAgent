"""Read only the specified historical Recuris logs over SSH. Emit event counts, never prompts or commands."""
import json, hashlib, sys, subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent
ARCHIVE=HERE.parents[1]/'reports/hld-recuris-mechanisms-20261022/audit-results.json'
PROGRAM=r"""
import json,hashlib,collections
from pathlib import Path
ROOT=Path('/mnt/sdb/home/lizh639')
allowed={'tb2-hld-recuris50-20261020','tb2-hld-recuris39-20261021','tb2-hld-recuris39-repair4-20261021','appworld-hld-recuris70-20261020'}
for rel,expected in files:
 p=(ROOT/rel).resolve()
 assert p.relative_to(ROOT).parts[0] in allowed and p.parts[-2:]==('recuris','events.jsonl')
 if not p.is_file():
  print(json.dumps(dict(sha=expected,missing=True)));continue
 data=p.read_bytes()
 assert hashlib.sha256(data).hexdigest()==expected
 checks=[]; calls={};changes=0; req=0
 for line,num in zip(data.splitlines(),range(1,10000000)):
  if not line.strip():continue
  x=json.loads(line)
  name=x.get('event')
  if name=='llm_stream_end':req+=1
  if name=='tool_dispatch':
   args=x.get('arguments') or {}
   cmd=args.get('command') if isinstance(args,dict) else None
   calls[x.get('callId')]=hashlib.sha256(cmd.encode()).hexdigest() if isinstance(cmd,str) and cmd.strip() else None
  if name=='tool_observation':changes+=1
  if name=='verification_execution_complete':
   checks.append(dict(n=num,goal=x.get('goal_id'),exit=x.get('exit_code'),command=calls.get(x.get('callId')),observations=changes))
 print(json.dumps(dict(sha=expected,checks=checks,completions=req),separators=(',',':')))
"""
def main():
    files=[]
    for r in json.loads(ARCHIVE.read_bytes())['records']:
        if r['arm']!='recuris' or r['group'] not in ['TB2-50','TB2-39','AppWorld-70'] or r['run_state'] not in ('done','graded') or r['score'] not in (0,1):continue
        p,=r['log_files']
        files.append((p.split('/mnt/sdb/home/lizh639/')[1],r['sha256'][p]))
    assert len(files)==156
    ssh=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12','-J','jumpServer',
         'research-host-2','python3 -B -']
    output=subprocess.run(ssh,input=('files='+repr(files)+'\n'+PROGRAM).encode(),stdout=subprocess.PIPE,check=True,timeout=180)
    rows=[json.loads(line) for line in output.stdout.splitlines()]
    assert [r['sha'] for r in rows]==[f[1] for f in files]
    print(len(rows),'logs',sum(bool(r.get('missing')) for r in rows),'missing')
    print(sum(len(r.get('checks',[])) for r in rows),'verification events')
    (HERE/'checks.json').write_text(json.dumps(rows,separators=(',',':')),encoding='utf8')
if __name__=='__main__':main()
