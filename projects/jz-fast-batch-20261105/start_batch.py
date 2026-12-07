"""Launch once only, after explicit fresh budget authorization."""
from pathlib import Path
import subprocess,json,os
R=Path(__file__).resolve().parent
assert str(R)=='/data/share/lizh639/jz-live-validation-20261104/fast-batch-20261105'
auth=json.loads((R/'authorization.json').read_bytes())
assert auth['status']=='approved' and auth['budget_cny']>0
assert not any((R/name).exists() for name in ('launch.json','live-status.json','USER-STOP.json'))
B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
env=dict(os.environ,PYTHONPATH=str(B/'OSWorld'))
with (R/'stdout.log').open('xb') as out,(R/'stderr.log').open('xb') as err:
    p=subprocess.Popen([str(B/'.venv/bin/python'),'/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py',
        str(B/'.venv/bin/python'),str(R/'run_batch.py')],cwd=R,env=env,stdout=out,stderr=err,start_new_session=True)
(R/'launch.json').write_text(json.dumps({'pid':p.pid,'budget_cny':auth['budget_cny'],'entry':'run_batch.py'},indent=2))
print(json.dumps({'pid':p.pid,'budget_cny':auth['budget_cny'],'started':True}))
