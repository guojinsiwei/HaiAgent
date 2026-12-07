from pathlib import Path
import json,subprocess
N=Path('/data/share/lizh639/kam-repair-run-20261029')
out={}
for p in (N/'environments/webarena_verified/preflights').glob('*/deployment.json'):
    r=json.loads(p.read_text());out[str(p)]={k:r.get(k) for k in ('stage','setup_phase','error','started','finished','worker_id','site_container_ids')}
for p in (N/'environments/webarena_verified/preflights').glob('*/*log*'):
    if p.is_file():out[str(p)]=p.read_text(errors='replace')[-1200:]
out['processes']=subprocess.run(['ps','-u','lizh639','-o','pid,ppid,etime,stat,comm'],capture_output=True,text=True).stdout[-20000:]
print(json.dumps(out))
