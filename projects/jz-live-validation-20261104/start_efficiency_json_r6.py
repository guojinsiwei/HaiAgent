from pathlib import Path
import subprocess,json
R=Path(__file__).resolve().parent
assert not (R/'workflow-efficiency-json-r6').exists()
python='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin/python'
credential='/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py'
with (R/'workflow-efficiency-json-r6.stdout.log').open('xb') as out,(R/'workflow-efficiency-json-r6.stderr.log').open('xb') as err:
    p=subprocess.Popen([python,credential,python,'-B',str(R/'propose_efficiency_json_r6.py')],cwd=R,stdout=out,stderr=err,start_new_session=True)
(R/'workflow-efficiency-json-r6-launch.json').write_text(json.dumps({'pid':p.pid,'total_limit_cny':10,'max_requests':1,'unknown_reservation_retained':True},indent=2))
print(json.dumps({'pid':p.pid,'started':True}))
