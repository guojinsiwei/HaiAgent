"""One explicit new graph evaluation, never the old candidate queue."""
from pathlib import Path
import subprocess,json,os,sys,re
R=Path(__file__).resolve().parent
candidate=sys.argv[1] if len(sys.argv)==2 else ''
assert re.fullmatch('[a-f0-9]{64}',candidate),'Explicit candidate ID required'
assert not (R/'evaluation-r6-launch.json').exists()
base=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
python=str(base/'.venv/bin/python');node=str(base/'.venv/bin/node')
credential='/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py'
env=dict(os.environ,PYTHONPATH=str(base/'OSWorld'))
with (R/'evaluation-r6.stdout.log').open('xb') as out,(R/'evaluation-r6.stderr.log').open('xb') as err:
    p=subprocess.Popen([python,credential,node,str(R/'targeted_workflow_r6.mjs'),'evaluate',candidate],cwd=R,env=env,stdout=out,stderr=err,start_new_session=True)
(R/'evaluation-r6-launch.json').write_text(json.dumps({'pid':p.pid,'candidate_id':candidate,'global_limit_cny':10,'worker_limit_cny':6,'per_arm_cny':2},indent=2))
print(json.dumps({'pid':p.pid,'started':True,'candidate_id':candidate}))
