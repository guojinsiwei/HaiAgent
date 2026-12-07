from pathlib import Path
import subprocess,json,os
R=Path(__file__).resolve().parent
assert not (R/'evaluation-r5-launch.json').exists()
python='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin/python'
node='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin/node'
credential='/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py'
env=dict(os.environ,PYTHONPATH='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/OSWorld')
with (R/'evaluation-r5.stdout.log').open('xb') as out,(R/'evaluation-r5.stderr.log').open('xb') as err:
    p=subprocess.Popen([python,credential,node,str(R/'evaluate_workflow_r5.mjs')],cwd=R,env=env,stdout=out,stderr=err,start_new_session=True)
(R/'evaluation-r5-launch.json').write_text(json.dumps({'pid':p.pid,'global_limit_cny':10,'worker_limit_cny':6,'per_arm_cny':2},indent=2))
print(json.dumps({'pid':p.pid,'started':True}))
