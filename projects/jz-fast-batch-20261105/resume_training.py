"""One explicit continuation, preserving episodes, ledger and frozen runtime."""
from pathlib import Path
import json,os,subprocess,shutil,sys
from batch_recovery import review_closed_reservations,validate_resume_source
R=Path(__file__).resolve().parent;B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
assert str(R)=='/data/share/lizh639/jz-live-validation-20261104/fast-batch-20261105'
launch=json.loads((R/'launch.json').read_bytes())
try:os.kill(launch['pid'],0)
except ProcessLookupError:pass
else:raise RuntimeError('Prior process still alive')
state=json.loads((R/'live-status.json').read_bytes())
assert state['status']=='stopped' and not (R/'USER-STOP.json').exists()
assert not (R/'batch-learning').exists() and not (R/'resume-1').exists()
auth=json.loads((R/'authorization.json').read_bytes());assert auth['status']=='approved' and auth['budget_cny']==10
reviewed=review_closed_reservations(R)
node=str(B/'.venv/bin/node');python=str(B/'.venv/bin/python')
resolved=json.loads(subprocess.check_output([node,str(R/'runtime/cli.mjs'),'runtime-config','--registry',str(R/'registry'),'--mode','enforce'],text=True))
manifest=json.loads((R/'manifest.json').read_bytes());rows=[t for t in manifest['tasks'] if t['split']=='train']
rows.sort(key=lambda row:({'os':0,'chrome':1,'vlc':2}[row['domain']],row['id']))
proofs={}
for index,row in enumerate(rows):
    label='train-'+str(index+1)
    if not (R/label).exists():continue
    task=json.loads((B/'OSWorld/evaluation_examples/examples'/row['domain']/(row['id']+'.json')).read_bytes())
    _,proofs[label]=validate_resume_source(R,label,task,resolved['runtime_sha256'],resolved['config'])
assert len(proofs)==6,'Unexpected checkpoint boundary'
archive=R/'resume-1';archive.mkdir()
for name in ('run_batch.py','launch.json','live-status.json','stdout.log','stderr.log','model-config.json'):
    shutil.copyfile(R/name,archive/name)
shutil.copyfile(R/'run_batch.resume.py',R/'run_batch.py')
(archive/'review.json').write_text(json.dumps({'retained_reservations':reviewed,'reused_sources':proofs,'budget_limit_cny':10},indent=2))
env=dict(os.environ,PYTHONPATH=str(B/'OSWorld'))
with (R/'stdout.resume-1.log').open('xb') as out,(R/'stderr.resume-1.log').open('xb') as err:
    process=subprocess.Popen([python,'/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py',python,
        str(R/'run_batch.py'),'--resume-training'],cwd=R,env=env,stdout=out,stderr=err,start_new_session=True)
record={'pid':process.pid,'budget_cny':10,'entry':'run_batch.py --resume-training','previous_pid':launch['pid'],
        'reused_training_tasks':6,'retained_unknown_cny':sum(r['retained_cny'] for r in reviewed)}
(R/'launch.json').write_text(json.dumps(record,indent=2));print(json.dumps(record))
