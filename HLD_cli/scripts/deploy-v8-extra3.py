"""Add three frozen-V8 tasks while preserving global two-slot admission."""
from pathlib import Path
import ast,base64,json,random,subprocess
work=Path(__file__).resolve().parents[2];out=work/'HLD_cli/verification/v8-extra3-20261201';out.mkdir(exist_ok=True)
first=json.loads((work/'HLD_cli/verification/v8-random5-20261201/selection.json').read_text())
audit=json.loads((work/'reports/hld-recuris-interaction-audit-20261022/audit.json').read_text())
pool=sorted(set(first['population'])-set(first['selected']));chosen=random.Random(20261202).sample(pool,3)
selection={'seed':20261202,'population':first['population'],'excluded':first['selected'],'selected':chosen,'method':'sample 3 of remaining84, independent of outcomes','historical_v7':[r for r in audit['tb89_records'] if r['arm']=='hld' and r['task'] in chosen]}
(out/'selection.json').write_text(json.dumps(selection,indent=2),encoding='utf-8')
source=ast.parse((Path(__file__).parent/'deploy-v8-random5.py').read_text())
remote=next(ast.literal_eval(n.value) for n in source.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='remote' for t in n.targets))
remote=remote.replace("root=home/'tb2-hld-v8-random5-20261201'","root=home/'tb2-hld-v8-extra3-20261201'").replace("root=root.with_name(root.name+'-r1')",'')
remote=remote.replace('len(names)==5','len(names)==3').replace("'task_count':5,'trial_count':5","'task_count':3,'trial_count':3").replace("'campaign_cny':40","'campaign_cny':24").replace("['tasks'])==5","['tasks'])==3").replace("total_trials=5,max_trials_with_retry=5","total_trials=3,max_trials_with_retry=3").replace("['campaign_cny']=40","['campaign_cny']=24").replace('campaign_limit_microcny=40000000','campaign_limit_microcny=24000000').replace('tb2v8r5-','tb2v8e3-').replace("'total_trials=5'","'total_trials=3'").replace('39831','39931').replace('39832','39932')
capacity=r'''
from pathlib import Path
import json,os,shutil
from queue_policy import candidates
PRIMARY=Path('/mnt/sdb/home/lizh639/tb2-hld-v8-random5-20261201-r1')
def external_rows():return []
def reserved_primary_slots():
 try:
  h=json.loads((PRIMARY/'health.json').read_text())
  pending=json.loads((PRIMARY/'maintenance/db-preflight-retry1/runtime.json').read_text())
 except (OSError,ValueError):return 1
 retry=[r for r in h.get('rows',[]) if r['job'].endswith('-preflight-retry1')]
 # The original queue has only FEAL left; its already-scheduled DB retry
 # needs one reserved slot during the hand-off as well.
 if retry and all(r['state'] in ('done','engineering_failure') for r in retry) and not h.get('active'):return 0
 return max(1,len(h.get('active',[])))
def choose(rows,active_arms,external):
 room=max(0,2-reserved_primary_slots()-len(active_arms))
 return candidates(rows,active_arms)[:room]
def space_ready(task,active):
 if len(active)>=2-reserved_primary_slots():return False
 mem=dict(line.split(':',1) for line in Path('/proc/meminfo').read_text().splitlines())
 return shutil.disk_usage('/var/lib/docker').free>(12+15*(len(active)+1))*2**30 and shutil.disk_usage(Path(__file__).parent).free>4*2**30 and int(mem['MemAvailable'].split()[0])*1024>12*2**30 and os.getloadavg()[0]<(os.cpu_count() or 1)*.9
'''
remote=remote.replace("# Archive contains frozen V8", "(root/'tb_capacity_policy.py').write_text("+repr(capacity)+")\n# Archive contains frozen V8")
cmd="python3 -c \"import base64;exec(base64.b64decode('"+base64.b64encode(remote.encode()).decode()+"'))\""
r=subprocess.run(['ssh','-T','-o','BatchMode=yes','-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236',cmd],input=json.dumps(selection),capture_output=True,text=True,timeout=240)
print(r.stdout);print(r.stderr[-2200:]);r.check_returncode()
