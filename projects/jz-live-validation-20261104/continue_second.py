"""Wait for this study's first process; run one predefined second task, same ledger."""
from pathlib import Path
import json,os,time,sqlite3,subprocess
R=Path(__file__).resolve().parent
first=json.loads((R/'launch.json').read_bytes())['pid']
for _ in range(180):
    if (R/'USER-STOP.json').exists():raise SystemExit('stopped')
    try:os.kill(first,0)
    except ProcessLookupError:break
    time.sleep(10)
else:raise SystemExit('first task still alive; no second launch')
state=json.loads((R/'live-status.json').read_bytes())
assert state['status']=='finished_real_task_stage'
with sqlite3.connect('file:'+str(R/'budget.sqlite')+'?mode=ro',uri=True) as db:
    assert db.execute("select count(*) from calls where status!='settled'").fetchone()[0]==0
    assert db.execute('select sum(charge) from calls').fetchone()[0]<6
for name in ('live-status.json','launch.json','study.stdout.log','study.stderr.log','selection.json'):
    target=R/('first-task-'+name);assert not target.exists();(R/name).rename(target)
python='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin/python'
credential='/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py'
env=dict(os.environ,JZ_ONLY_TASK='3ce045a0-877b-42aa-8d2c-b4a863336ab8',JZ_TASK_LABEL='task-2')
with (R/'study.stdout.log').open('xb') as out,(R/'study.stderr.log').open('xb') as err:
    process=subprocess.Popen([python,credential,python,'-B',str(R/'run_study.py')],cwd=R,env=env,stdout=out,stderr=err,start_new_session=True)
(R/'launch.json').write_text(json.dumps({'pid':process.pid,'budget_cny':10,'directory':str(R),'stage':'second predefined real task; cumulative ledger unchanged'},indent=2))
