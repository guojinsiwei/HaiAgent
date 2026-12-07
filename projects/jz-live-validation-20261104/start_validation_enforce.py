from pathlib import Path
import subprocess,json
R=Path(__file__).resolve().parent
assert not (R/'validation-source-task2-enforce').exists()
python='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin/python'
credential='/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py'
with (R/'validation-enforce.stdout.log').open('xb') as out,(R/'validation-enforce.stderr.log').open('xb') as err:
    p=subprocess.Popen([python,credential,python,'-B',str(R/'collect_validation_enforce.py')],cwd=R,stdout=out,stderr=err,start_new_session=True)
(R/'validation-enforce-launch.json').write_text(json.dumps({'pid':p.pid,'total_limit_cny':10,'phase_limit_cny':2,'learning_disabled':True},indent=2))
print(json.dumps({'pid':p.pid,'started':True}))
