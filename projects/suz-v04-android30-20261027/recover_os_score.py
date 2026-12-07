"""Grade the exact retained VM using official postconfig/getter/metric, no model."""
import hashlib,json,pathlib,sys,time,types
P=pathlib.Path('/data/share/lizh639');N=P/'suz-v04-android30-20261027';E=P/'gui-methods-3x80-20261026/opencua-r1/environments/osworld/agent_s1_fixed'
task_id='01b269ae-2111-4a07-81fd-3fcd711993b0';out=E/'runs/agent_s1_fixed'/task_id;target=out/'grading-recovery-20261027';target.mkdir(exist_ok=True)
assert not (target/'recovered-grading.json').exists(),'Already recovered; do not repeat postconfig'
import docker
c=docker.from_env(timeout=90);rows=json.loads((N/'validation/osworld-recovery-candidates.json').read_text())['candidates']
assert len(rows)==1;container=c.containers.get(rows[0]['Id']);a=container.attrs
assert a['Config']['Labels'].get('owner')=='lizh639'
assert any(m.get('Source')==str(E/'vm/Ubuntu.qcow2') for m in a['Mounts'])
port=int(a['NetworkSettings']['Ports']['5000/tcp'][0]['HostPort'])
sys.path[:0]=[str(E/'OSWorld'),str(N)]
from desktop_env.controllers.python import PythonController
from desktop_env.controllers.setup import SetupController
from desktop_env.evaluators.getters.file import get_vm_file
from desktop_env.evaluators.metrics.table import compare_table
from deadline_guard import evaluate
rows=json.loads((E/'task-manifest.json').read_text())['tasks'];row=next(r for r in rows if r['id']==task_id);task=json.loads((E/row['path']).read_text());ev=task['evaluator']
assert ev['func']=='compare_table'
cache=pathlib.Path(json.loads((out/'worker-status.json').read_text())['attempt_directory'])/'evaluation-cache'
gold=cache/task_id/'Student_Level_Fill_Blank_gold.xlsx'
provenance=json.loads((cache/'fixture-provenance.json').read_text());trusted=next(r for r in provenance if r['file'].endswith('/Student_Level_Fill_Blank_gold.xlsx'))
assert hashlib.sha256(gold.read_bytes()).hexdigest()==trusted['sha256']
controller=PythonController('127.0.0.1',port);env=types.SimpleNamespace(controller=controller,cache_dir=str(target))
def grade():
 setup=SetupController('127.0.0.1',server_port=port,cache_dir=str(target))
 assert setup.setup(ev.get('postconfig',[]),False) is not False,'Official postconfig failed'
 result=get_vm_file(env,ev['result']);assert result and pathlib.Path(result).is_file()
 return float(compare_table(result,str(gold),**ev.get('options',{})))
score=evaluate(types.SimpleNamespace(evaluate=grade),300)
calls={}
for line in (out/'cost-ledger.jsonl').read_text().splitlines():
 r=json.loads(line);calls[r['id']]=r
record=dict(time=time.time(),task_id=task_id,official_score=score,recovered_grading=True,extra_model_calls=0,
 container=container.id,server_port=port,official_postconfig=ev.get('postconfig',[]),metric='compare_table',options=ev['options'],
 result_sha256=hashlib.sha256((target/ev['result']['dest']).read_bytes()).hexdigest(),expected_sha256=trusted['sha256'],
 provenance='exact VM matched by official boot receipt time, owner label, and arm-specific VM bind; no environment reset',
 original_failure='Outer worker timeout during solving; original logs retained',model_requests=len(calls),
 total_accounted_cny=sum(r['charge_cny'] for r in calls.values()))
(target/'recovered-grading.json').write_text(json.dumps(record,indent=2));(out/'recovered-grading.json').write_text(json.dumps(record,indent=2))
assert not (out/'result.json').exists(),'Never overwrite an original result'
(out/'result.json').write_text(json.dumps(dict(**record,phase='graded',error=None,agent_status='outer_worker_timeout_during_solving',outcome_kind='engineering_recovered_grading'),indent=2))
print(json.dumps(record))
