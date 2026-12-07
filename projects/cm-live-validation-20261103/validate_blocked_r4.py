"""Exercise one real worker cycle for the unchanged suite without model credentials."""
from pathlib import Path
import argparse
import json
import os
import sqlite3
import subprocess

root = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('--revision', default='r4')
revision = parser.parse_args().revision
assert revision.isalnum()
base = Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
config = json.loads((root/'background-r3.json').read_bytes())
workspace = root/f'background-work-{revision}'
assert not workspace.exists(), 'preserve earlier worker evidence'
config.update(registry=str(root/f'registry-{revision}'), workspace=str(workspace), budget_cny=8.4588516)
config_path = root/f'background-{revision}.json'
assert not config_path.exists()
config_path.write_text(json.dumps(config, indent=2)+'\n')

def balance():
    with sqlite3.connect('file:'+str(root/'budget.sqlite')+'?mode=ro', uri=True) as db:
        return [list(row) for row in db.execute('select bucket,status,count(*),sum(charge) from calls group by bucket,status order by bucket,status')]

before = balance()
assert all(row[1]=='settled' for row in before)
assert abs(sum(row[3] for row in before)-0.196626) < 1e-9
env = dict(os.environ)
env.pop('SUZ_API_KEY', None)
env['PYTHONPATH'] = str(base/'OSWorld')
env['PYTHONDONTWRITEBYTECODE'] = '1'
with (root/f'background-{revision}-cycle.stdout.log').open('xb') as stdout, (root/f'background-{revision}-cycle.stderr.log').open('xb') as stderr:
    subprocess.run([str(base/'.venv/bin/node'),str(root/f'runtime-{revision}/background.mjs'),
                    '--config',str(config_path),'--once','yes'],env=env,stdout=stdout,stderr=stderr,check=True,timeout=180)
state = json.loads((workspace/'background-state.json').read_bytes())
job, = state['jobs'].values()
assert job['status'] == 'blocked_coverage', job
assert job['coverage']['reason_code'] == 'suite_does_not_expose_candidate_change', job
assert job['attempts'] == []
assert state['spent_cny'] == state['reserved_cny'] == 0
assert balance() == before
registry = json.loads((root/f'registry-{revision}/experience-store.json').read_bytes())
assert registry['versions'][registry['active']]['experiences'] == []
assert not any(row['action']=='promote' for row in registry['history'])
result = {'runtime_sha256':registry['runtime_sha256'],'job_id':job['id'],
          'candidate_id':job['candidate_id'],'status':job['status'],
          'reason_code':job['coverage']['reason_code'],'paid_attempts':0,'new_model_calls':0,
          'new_gui_actions':0,'budget_rows_unchanged':True,'study_settled_cny':sum(row[3] for row in before),
          'study_reserved_cny':0,'active_experiences':0,'published_candidates':0,
          'worker_running':False,'model_credential_supplied':False,'candidate_retained':True}
(root/f'blocked-coverage-{revision}-result.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result))
