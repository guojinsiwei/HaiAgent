from pathlib import Path
import json,os,subprocess
R=Path(__file__).resolve().parent;ORIGIN=R.parent/'miniwob-20261105'
B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
assert json.loads((R/'authorization.json').read_bytes())['budget_cny']==100
assert len(json.loads((R/'manifest.json').read_bytes())['jobs'])==300
assert (R/'frozen-version.json').exists()
assert not (R/'launch.json').exists() and not (R/'status.json').exists()
env=dict(os.environ,PYTHONPATH=str(ORIGIN/'deps'),PLAYWRIGHT_BROWSERS_PATH=str(ORIGIN/'browsers'),
    MINIWOB_URL=(ORIGIN/'miniwob-frozen/miniwob/html/miniwob').as_uri()+'/',PATH=str(B/'.venv/bin')+os.pathsep+os.environ['PATH'])
with (R/'batch.log').open('x') as log:
    p=subprocess.Popen([str(B/'.venv/bin/python'),'/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py',
        str(B/'.venv/bin/python'),str(R/'run_300.py')],cwd=R,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
value={'pid':p.pid,'workers':4,'budget_cny':100,'episodes':300,'per_arm':100}
(R/'launch.json').write_text(json.dumps(value,indent=2));print(json.dumps(value))
