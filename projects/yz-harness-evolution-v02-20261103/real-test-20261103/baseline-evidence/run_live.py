from pathlib import Path
import json,subprocess,time
R=Path(__file__).resolve().parent
PY='/data/share/lizh639/methods-form-repair-20261030/.venv/bin/python'
plan=json.loads((R/'plan.json').read_text())
rows=[]
for case in plan['selection']:
    pre=json.loads((R/'validate'/case/'A/result.json').read_text())
    assert pre['input_sha256']==pre['original_input_sha256'] and pre['ledger_closed']
    assert pre['status'] in ['gate_passed','original_error_reproduced']
    assert not (R/'live'/case/'A/result.json').exists()
    with (R/(case+'-live.log')).open('w') as f:
        p=subprocess.run([PY,str(R/'worker.py'),'A',case,'live'],stdout=f,stderr=subprocess.STDOUT,timeout=2100)
    result=R/'live'/case/'A/result.json'
    row=json.loads(result.read_text()) if result.exists() else {'id':case,'status':'worker_failed','ledger_closed':False}
    rows.append(row)
    (R/'live-status.json').write_text(json.dumps({'rows':rows,'time':time.time(),'done':False},indent=2))
    if not row.get('ledger_closed') or row.get('status') in ['engineering_error','fixture_unavailable','worker_failed','transport_or_budget_interruption']:break
(R/'live-status.json').write_text(json.dumps({'rows':rows,'time':time.time(),'done':True},indent=2))
