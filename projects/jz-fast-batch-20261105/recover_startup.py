"""One audited retry of a zero-model-call startup failure; keep the same budget."""
from pathlib import Path
import json,os,shutil,sqlite3,sys,subprocess
R=Path(__file__).resolve().parent
assert str(R)=='/data/share/lizh639/jz-live-validation-20261104/fast-batch-20261105'
launch=json.loads((R/'launch.json').read_bytes())
try:os.kill(launch['pid'],0)
except ProcessLookupError:pass
else:raise RuntimeError('Original process still alive')
state=json.loads((R/'live-status.json').read_bytes());assert state['status']=='stopped'
assert all(row.get('model_requests')==0 and row.get('total_accounted_cny')==0 and row.get('executed_batches')==0 for row in state['results'])
if (R/'budget.sqlite').exists():
    with sqlite3.connect('file:'+str(R/'budget.sqlite')+'?mode=ro',uri=True) as db:
        assert db.execute('select count(*) from calls').fetchone()[0]==0
archive=R/'startup-failure-1';archive.mkdir()
names=['launch.json','live-status.json','stdout.log','stderr.log','model-config.json','USER-STOP.json']+['train-'+str(i) for i in range(1,9)]
for name in names:
    source=R/name
    assert source.resolve().is_relative_to(R) and (archive/name).resolve().is_relative_to(archive)
    if source.exists():source.rename(archive/name)
shutil.copyfile(R/'run_batch.py',archive/'run_batch.py')
(R/'run_batch.fixed.py').replace(R/'run_batch.py')
sys.path.insert(0,str(R));from run_batch import initialize_controls
initialize_controls(R)
sys.path.insert(0,str(R/'runtime/yz_source'))
from python.request_gate import request_slot,controller_slot
cfg={'transport_gate_directory':str(R/'control/transport'),'controller_gate_directory':str(R/'control/controller')}
with request_slot(cfg),controller_slot(cfg):pass
(R/'startup-repair.json').write_text(json.dumps({'archive':str(archive),'failed_episodes':len(state['results']),
    'paid_calls_before_retry':0,'shared_budget_unchanged':True,'native_gates_verified':True},indent=2))
subprocess.run([sys.executable,str(R/'start_batch.py')],check=True)
