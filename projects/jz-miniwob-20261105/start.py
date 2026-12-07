from pathlib import Path
import json,os,subprocess
R=Path(__file__).resolve().parent
B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
assert json.loads((R/'smoke.json').read_bytes())['passed']
assert json.loads((R/'authorization.json').read_bytes())['budget_cny']==20
assert not (R/'launch.json').exists() and not (R/'status.json').exists()
env=dict(os.environ,PYTHONPATH=str(R/'deps'),PLAYWRIGHT_BROWSERS_PATH=str(R/'browsers'),
         MINIWOB_URL=(R/'miniwob-frozen/miniwob/html/miniwob').as_uri()+'/')
with (R/'batch.log').open('x') as log:
    p=subprocess.Popen([str(B/'.venv/bin/python'),'/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py',
        str(B/'.venv/bin/python'),str(R/'run_batch.py')],cwd=R,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
value={'pid':p.pid,'workers':4,'budget_cny':20,'episodes':8}
(R/'launch.json').write_text(json.dumps(value,indent=2));print(json.dumps(value))
