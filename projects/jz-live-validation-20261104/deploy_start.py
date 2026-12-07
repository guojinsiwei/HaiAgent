from pathlib import Path
import json,subprocess,tarfile,os
R=Path(__file__).resolve().parent
assert str(R)=='/data/share/lizh639/jz-live-validation-20261104'
assert not (R/'live-status.json').exists() and not (R/'launch.json').exists()
with tarfile.open(R/'jz-runtime.tar.gz') as tar:
    for member in tar.getmembers():
        assert member.isfile() and (R/member.name).resolve().is_relative_to(R/'runtime')
    tar.extractall(R)
for pool in ('transport','controller'):
    p=R/'control'/pool;p.mkdir(parents=True)
    (p/'settings.json').write_text(json.dumps({'max_inflight':1}))
    (p/'health.json').write_text(json.dumps({'consecutive_failures':0,'retry_at':0}))
    (p/'slot-0.lock').touch()
python='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin/python'
credential='/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py'
env=dict(os.environ,PYTHONUNBUFFERED='1')
with (R/'study.stdout.log').open('xb') as out,(R/'study.stderr.log').open('xb') as err:
    child=subprocess.Popen([python,credential,python,'-B',str(R/'run_study.py')],cwd=R,env=env,stdout=out,stderr=err,start_new_session=True)
(R/'launch.json').write_text(json.dumps({'pid':child.pid,'budget_cny':10,'directory':str(R)},indent=2))
print(json.dumps({'pid':child.pid,'started':True}))
