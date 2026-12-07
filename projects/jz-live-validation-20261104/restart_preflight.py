from pathlib import Path
import json,subprocess,os,sqlite3
R=Path(__file__).resolve().parent
state=json.loads((R/'live-status.json').read_bytes())
assert state['status']=='stopped' and state['error_type']=='FileNotFoundError' and 'LICENSE' in state['error']
assert state['accounting']==[]
if (R/'budget.sqlite').exists():
    with sqlite3.connect('file:'+str(R/'budget.sqlite')+'?mode=ro',uri=True) as db:
        assert db.execute('select count(*) from calls').fetchone()[0]==0
pid=json.loads((R/'launch.json').read_bytes())['pid']
try:os.kill(pid,0)
except ProcessLookupError:pass
else:raise RuntimeError('previous process still alive')
for name in ('live-status.json','launch.json','study.stdout.log','study.stderr.log','task-1'):
    target=R/('preflight-failed-'+name)
    assert not target.exists() and target.resolve().is_relative_to(R)
    (R/name).rename(target)
python='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin/python'
credential='/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py'
with (R/'study.stdout.log').open('xb') as out,(R/'study.stderr.log').open('xb') as err:
    child=subprocess.Popen([python,credential,python,'-B',str(R/'run_study.py')],cwd=R,stdout=out,stderr=err,start_new_session=True)
(R/'launch.json').write_text(json.dumps({'pid':child.pid,'budget_cny':10,'directory':str(R),'repair':'add missing upstream license, zero previous API calls'},indent=2))
print(json.dumps({'pid':child.pid,'started':True}))
