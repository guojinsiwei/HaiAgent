from pathlib import Path
import subprocess,tarfile,io
ROOT=Path(__file__).resolve().parent
remote=r'''
from pathlib import Path
import tarfile,io,sys
N=Path('/data/share/lizh639/kam-stability-rollout-20261029');buf=io.BytesIO()
with tarfile.open(fileobj=buf,mode='w:gz') as t:
 for name in ['release_gate.py','run_job.py','runtime_preflight.py','preflight_web_grader.py','jobs.json','rollout-plan.json','release.json','preflight-processes.json']:
  p=N/name
  if p.is_file():t.add(p,arcname=name,recursive=False)
 for b in ['osworld','webarena_verified']:
  for p in (N/'environments'/b).glob('*.py'):t.add(p,arcname=str(p.relative_to(N)),recursive=False)
 for tid in ['214','96','358','492','636']:
  for name in ['controller.json','agent.jsonl','transport-events.jsonl']:
   p=N/'environments/webarena_verified/runs/suz'/tid/name
   if p.exists():t.add(p,arcname=str(p.relative_to(N)),recursive=False)
sys.stdout.buffer.write(buf.getvalue())
'''
args=['ssh','-i','C:/Users/54177/.ssh/cubestudio_notebook','-o','IdentitiesOnly=yes','-o','BatchMode=yes','-o','ConnectTimeout=12','-J','jumpServer','lizh639@172.16.156.27','python3 -']
r=subprocess.run(args,input=remote.encode(),capture_output=True,timeout=180,check=True)
dest=ROOT/'engineering-sources-20261029';dest.mkdir(exist_ok=False)
with tarfile.open(fileobj=io.BytesIO(r.stdout),mode='r:gz') as t:t.extractall(dest,filter='data')
print(str(dest))
