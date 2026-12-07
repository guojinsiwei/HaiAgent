import sys,json
from pathlib import Path
sys.path.insert(0,'SAGE_v6/experiments')
from server_command import run
code="""import json,sys,pathlib,shutil,hashlib,subprocess,os,time
payload=json.load(sys.stdin)
base=pathlib.Path('/data/share/lizh639/sage-evolution-diagnostic-20261125')
assert not base.exists()
base.mkdir()
py='/data/share/lizh639/sage-3.0.3-zhb186-20261120/.venv/bin/python'
for arm in ['v4','v5','v6']:
 source=pathlib.Path('/data/share/lizh639')/('sage-v6-learning93-20261125' if arm=='v6' else 'sage-v4-v5-matched93-envfix-20261125')
 root=base/arm;root.mkdir()
 for name in ['src','shared_gui.py','deployment.json','learning-plan.json' if arm=='v6' else 'matched-plan.json','runner.py' if arm=='v6' else 'regression.py','campaign.py' if arm=='v6' else 'matched_learning.py']:
  p=source/name
  if p.is_dir():shutil.copytree(p,root/name)
  else:shutil.copy2(p,root/name)
 cfg=json.loads((root/'deployment.json').read_text());cfg['task_concurrency']=1
 (root/'deployment.json').write_text(json.dumps(cfg))
 (root/'SOURCE.json').write_text(json.dumps({'source':str(source)}))
 (root/'driver.py').write_text(payload['driver'])
 for n in ['jobs','logs','workers','request-holds','rounds']:(root/n).mkdir()
 pins={p:h for p,h in json.loads((source/'deployment-pins.json').read_text()).items() if not p.startswith(str(source)+'/')}
 for p in root.rglob('*'):
  if p.is_file():pins[str(p)]=hashlib.sha256(p.read_bytes()).hexdigest()
 (root/'deployment-pins.json').write_text(json.dumps(pins))
# A single sequential owner keeps diagnostic GUI concurrency at one.
script='''import subprocess,sys,json,time
from pathlib import Path
r=Path(__file__).resolve().parent
for arm in ['v4','v5','v6']:
 with (r/(arm+'.log')).open('x') as log:
  p=subprocess.run([sys.executable,'-Bu',str(r/arm/'driver.py'),arm],cwd=r/arm,stdout=log,stderr=subprocess.STDOUT)
 (r/(arm+'-exit.json')).write_text(json.dumps(dict(returncode=p.returncode,at=time.time())))
'''
(base/'coordinator.py').write_text(script)
with (base/'coordinator.log').open('x') as log:
 p=subprocess.Popen([py,'-Bu',str(base/'coordinator.py')],cwd=base,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
 receipt=dict(root=str(base),pid=p.pid,start=(pathlib.Path('/proc')/str(p.pid)/'stat').read_text().split()[21])
 (base/'LAUNCHED.json').write_text(json.dumps(receipt));print(json.dumps(receipt))
"""
print(run(code,json.dumps({'driver':Path('projects/sage-evolution-diagnostic-20261125/driver.py').read_text(encoding='utf-8-sig')}),timeout=90))
