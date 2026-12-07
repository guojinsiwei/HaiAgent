"""Read-only inspection of the frozen campaign infrastructure; no solver calls."""
from pathlib import Path
import base64, json, subprocess

out=Path(__file__).resolve().parents[1]/'verification/v7-repair2-20261202/runtime-inspection'
out.mkdir(exist_ok=True)
remote=r'''
from pathlib import Path
import tarfile,json
r=Path('/mnt/sdb/home/lizh639/tb2-hld-v7-cli-paired5-20261202')
result={}
with tarfile.open(r/'runtime-final.tar.gz') as t:
 for name in ['kz/shared-budget.mjs','kz/container-run.mjs','kz/.runtime/hld-old.patch.yml','kz/.runtime/hld-new-context.patch.yml']:
  result[name]=t.extractfile(name).read().decode()
for name in ['budget_classification.py','agents.py','campaign.py','budget-profile.json','protocol.json','queue_policy.py']:
 result[name]=(r/name).read_text()
result['health-snapshot.json']=(r/'health.json').read_text()
print(json.dumps(result))
'''
cmd='python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode(remote.encode()).decode()+'\'))"'
r=subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=12','-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236',cmd],capture_output=True,text=True,timeout=45)
r.check_returncode()
data=json.loads(r.stdout)
for name,body in data.items():
 (out/name.replace('/','__')).write_text(body,encoding='utf-8')
print(json.dumps({'saved':str(out),'files':list(data)}))
