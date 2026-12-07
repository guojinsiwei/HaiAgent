"""One explicit continuation launch; refuses duplicate or concurrent execution."""
from pathlib import Path
import json,os,subprocess
R=Path(__file__).resolve().parent;B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
assert str(R)=='/data/share/lizh639/jz-live-validation-20261104/fast-batch-20261105'
assert not any((R/name).exists() for name in ('continuation-r2','launch-continuation-r2.json','USER-STOP.json'))
python=str(B/'.venv/bin/python')
result=subprocess.run([python,str(R/'continue_evaluation_r2.py'),'--check-only'],check=True,capture_output=True,text=True)
proof=json.loads(result.stdout)
assert proof['status']=='continuation_preflight_passed'
with (R/'stdout.continuation-r2.log').open('xb') as out,(R/'stderr.continuation-r2.log').open('xb') as err:
    p=subprocess.Popen([python,'/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py',python,
        str(R/'continue_evaluation_r2.py')],cwd=R,env=dict(os.environ,PYTHONPATH=str(B/'OSWorld')),
        stdout=out,stderr=err,start_new_session=True)
record={'pid':p.pid,'previous_pid':proof['previous_pid'],'budget_cny':10,
    'entry':'continue_evaluation_r2.py','reused_validation_tasks':len(proof['reused_validation']),
    'missing_validation_task_ids':proof['missing_validation_task_ids'],'status_file':'continuation-r2/status.json'}
(R/'launch-continuation-r2.json').write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps(record))
