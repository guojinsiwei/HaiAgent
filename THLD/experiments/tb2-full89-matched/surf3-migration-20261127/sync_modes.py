from pathlib import Path
import base64,json,subprocess
code=r'''
from pathlib import Path
import json,stat
r=Path('/mnt/sdb/home/lizh639/thld-tb2-full89-matched-20261126')
d=json.loads((r/'ready.json').read_text());modes={}
for b in d['batches']:
 base=Path(b['base']);root=base/'dependencies/official/tasks'
 for p in [root,*root.rglob('*'),base/'dependencies/network_proxy.py']:
  if not p.is_symlink():modes['benchmarks/'+base.name+'/'+str(p.relative_to(base))]=stat.S_IMODE(p.stat().st_mode)
print(json.dumps(modes))
'''
def command(s):return 'python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode(s.encode()).decode()+'\'))"'
result=subprocess.run(['ssh','-T','-o','ConnectTimeout=15','-o','IPQoS=none','-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236',command(code)],capture_output=True,text=True,check=True,timeout=180)
data=json.loads(result.stdout);(Path(__file__).parent/'FILE-MODES.json').write_text(json.dumps(data,indent=2))
apply=r'''
from pathlib import Path
import json,sys
r=Path('/mnt/data3/surf3/thld-tb2-full89-20261127');m=json.load(sys.stdin)
for name,mode in m.items():
 p=r/name;assert r in p.resolve().parents and name.startswith('benchmarks/')
 assert not p.is_symlink();p.chmod(mode)
(r/'FILE-MODES.json').write_text(json.dumps(m,indent=2));print('Historical file modes restored:',len(m))
'''
subprocess.run(['ssh','-T','surf3-new',command(apply)],input=json.dumps(data),text=True,check=True)
