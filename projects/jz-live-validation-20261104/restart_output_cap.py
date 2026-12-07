from pathlib import Path
import json,subprocess,os,sqlite3
R=Path(__file__).resolve().parent
state=json.loads((R/'live-status.json').read_bytes())
assert state['status']=='finished_real_task_stage'
assert len(state['results'])==1 and state['results'][0]['agent_status']=='output cap exceeds configured limit'
assert state['results'][0]['executed_batches']==0
with sqlite3.connect('file:'+str(R/'budget.sqlite')+'?mode=ro',uri=True) as db:
    assert db.execute("select count(*) from calls where status!='settled'").fetchone()[0]==0
    assert db.execute('select sum(charge) from calls').fetchone()[0]<1
pid=json.loads((R/'launch.json').read_bytes())['pid']
try:os.kill(pid,0)
except ProcessLookupError:pass
else:raise RuntimeError('old process still alive')
assert json.loads((R/'USER-STOP.json').read_bytes())['reason'].startswith('engineering pause')
for name in ('live-status.json','launch.json','study.stdout.log','study.stderr.log','task-1','USER-STOP.json','selection.json'):
    target=R/('output-cap-failed-'+name)
    assert not target.exists() and target.resolve().is_relative_to(R)
    (R/name).rename(target)
# The existing 10 CNY SQLite ledger and the 8 CNY task bucket are retained.
python='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin/python'
credential='/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py'
with (R/'study.stdout.log').open('xb') as out,(R/'study.stderr.log').open('xb') as err:
    child=subprocess.Popen([python,credential,python,'-B',str(R/'run_study.py')],cwd=R,stdout=out,stderr=err,start_new_session=True)
(R/'launch.json').write_text(json.dumps({'pid':child.pid,'budget_cny':10,'directory':str(R),'repair':'restore native role/output cap compatibility; preserve all previous charges'},indent=2))
print(json.dumps({'pid':child.pid,'started':True}))
