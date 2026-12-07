"""One bounded inheritance smoke after native publication only."""
from pathlib import Path
import subprocess,json,os
R=Path(__file__).resolve().parent
reg=json.loads((R/'registry-r8/experience-store.json').read_bytes())
assert reg['history'][-1]['action']=='promote'
assert reg['reports'][reg['history'][-1]['report_id']]['eligible'] is True
assert not (R/'inheritance-new-task-r8').exists()
assert not (R/'inheritance-r8-launch.json').exists()
python='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin/python'
credential='/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py'
env=dict(os.environ,PYTHONPATH='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/OSWorld')
with (R/'inheritance-r8.stdout.log').open('xb') as out,(R/'inheritance-r8.stderr.log').open('xb') as err:
    p=subprocess.Popen([python,credential,python,'-B',str(R/'verify_inheritance_r8.py')],cwd=R,env=env,stdout=out,stderr=err,start_new_session=True)
(R/'inheritance-r8-launch.json').write_text(json.dumps({'pid':p.pid,'global_limit_cny':10,'phase_limit_cny':1.5,'max_steps':2,'max_requests':20},indent=2))
print(json.dumps({'pid':p.pid,'started':True}))
