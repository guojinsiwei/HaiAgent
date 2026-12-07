"""Read every available model/tool event in both new campaigns and paired HLD runs."""
from pathlib import Path
import base64,gzip,importlib.util,json,subprocess,shlex
R=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('history_export',R.parents[1]/'scripts/export_history.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
code="ROOTS="+repr(['/mnt/data3/surf3/t-hld-v05-matched15-20261201','/mnt/data3/surf3/t-hld-v05-extra15-20261201'])+'\n'+m.REMOTE
code=code.replace('print(json.dumps(dict(trajectories=out,errors=errors)))',"import gzip,base64;print(base64.b64encode(gzip.compress(json.dumps(dict(trajectories=out,errors=errors)).encode())).decode())")
def run(ssh,code):
 cmd='python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode(code.encode()).decode()+'\'))"'
 if ssh==['surf3-new']:
  # Container-owned archives are mode600/root. Mount only these experiment roots
  # read-only in a zero-network diagnostic helper; never change ownership/modes.
  args=['docker','run','--rm','--network','none','--entrypoint','python3']
  for name in ['t-hld-v05-matched15-20261201','t-hld-v05-extra15-20261201']:
   path='/mnt/data3/surf3/'+name;args+=['--mount',f'type=bind,src={path},dst={path},readonly']
  args+=['alexgshaw/qemu-alpine-ssh:20251031','-c',"import base64;exec(base64.b64decode('"+base64.b64encode(code.encode()).decode()+"'))"]
  cmd=shlex.join(args)
 p=subprocess.run(['ssh','-T','-o','BatchMode=yes',*ssh,cmd],capture_output=True,text=True,timeout=240)
 if p.returncode:raise RuntimeError(p.stderr[-1000:])
 return json.loads(gzip.decompress(base64.b64decode(p.stdout)))
if (R/'deep-new.json').exists():
 new=json.loads((R/'deep-new.json').read_text(encoding='utf-8'))
else:
 new=run(['surf3-new'],code)
 (R/'deep-new.json').write_text(json.dumps(new,ensure_ascii=False),encoding='utf-8')
assert len(new['trajectories'])==29 and not new['errors']
tasks=[r['task'] for folder in ['correctness15-20261130','v05-extra15-20261201'] for r in json.loads((R.parents[1]/'experiments'/folder/'historical-hld.json').read_text())]
code=r'''
from pathlib import Path
import json,gzip,base64
base=Path('/mnt/sdb/home/lizh639/tb2-hld-recuris50-20261020/jobs');out=[]
for task in TASKS:
 matches=list(base.glob('*-hld-'+task+'/*/agent/live/dsh.jsonl'));assert len(matches)==1,(task,len(matches))
 p=matches[0];events=[json.loads(s) for s in p.read_text(errors='replace').splitlines() if s.strip()]
 out.append(dict(task=task,path=str(p),events=events))
print(base64.b64encode(gzip.compress(json.dumps(out).encode())).decode())
'''
old=run(['-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236'],'TASKS='+repr(tasks)+'\n'+code)
(R/'deep-hld.json').write_text(json.dumps(old,ensure_ascii=False),encoding='utf-8')
print(json.dumps(dict(new_runs=len(new['trajectories']),new_steps=sum(len(t['steps']) for t in new['trajectories']),hld_runs=len(old),hld_events=sum(len(t['events']) for t in old))))
