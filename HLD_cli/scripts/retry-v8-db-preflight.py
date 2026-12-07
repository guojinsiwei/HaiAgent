"""One authorized zero-call preflight recovery, resumed through original queue."""
from pathlib import Path
import base64,json,subprocess
remote=r'''
from pathlib import Path
import sys,json,time,subprocess,fcntl,sqlite3,os
root=Path('/mnt/sdb/home/lizh639/tb2-hld-v8-random5-20261201-r1')
sys.path.insert(0,str(root))
from recovery import owned_alive,completed_attempt
from storage import supervisor_lock,atomic_json
receipt=root/'maintenance/db-preflight-retry1';receipt.mkdir(parents=True,exist_ok=True)
lock=(receipt/'retry.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
assert not (receipt/'resume-intent.json').exists(),'Already admitted; do not repeat'
secret=json.load(sys.stdin)
atomic_json(receipt/'runtime.json',{'pid':os.getpid(),'state':'waiting_for_main_queue','task':'db-wal-recovery','automatic_paid_retries':False})
while True:
 if (root/'USER-STOP').exists():raise RuntimeError('User stop')
 state=json.loads((root/'admissions.json').read_text())
 if not owned_alive(state.get('supervisor_identity')):break
 time.sleep(5)
with supervisor_lock(root):
 state=json.loads((root/'admissions.json').read_text());assert not owned_alive(state.get('supervisor_identity'))
 assert state['state']=='finished' and not state.get('active')
 original=next(r for r in state['rows'] if r['task']=='db-wal-recovery')
 assert original['state']=='engineering_failure' and original.get('result',{}).get('reason')=='preflight_failed'
 assert not original.get('attempt_id') and completed_attempt(root,original,True)
 db=sqlite3.connect('file:'+str(root/'spending.sqlite')+'?mode=ro',uri=True)
 assert db.execute('select count(*) from calls where job=?',(original['job'],)).fetchone()[0]==0
 db.close()
 atomic_json(receipt/'before.json',state)
 row={'task':'db-wal-recovery','arm':'hld-old','stage':'retry','job':original['job']+'-preflight-retry1','budget_job':original['job'],'original_job':original['job'],'state':'pending','authorization':'User requested preflight rerun; exactly one new preflight, paid solving only after preflight passes'}
 assert not any(r['job']==row['job'] for r in state['rows'])
 state['rows'].append(row);state['state']='reconciled'
 atomic_json(receipt/'resume-intent.json',{'job':row['job'],'original_model_calls':0,'budget_job':original['job'],'model_requests_limit':400,'tools_limit':600,'solver_seconds':7200,'original_budget_cny':8})
 atomic_json(root/'admissions.json',state)
result=subprocess.run([str(root/'venv/bin/python'),str(root/'campaign.py'),'--resume'],input=json.dumps(secret),capture_output=True,text=True,timeout=90)
safe=(result.stdout+result.stderr).replace(secret['key'],'[redacted]')
atomic_json(receipt/'runtime.json',{'pid':os.getpid(),'state':'resumed' if result.returncode==0 else 'resume_failed','exit_code':result.returncode,'output':safe})
assert result.returncode==0,safe
'''
launch=r'''
from pathlib import Path
import sys,json,subprocess
root=Path('/mnt/sdb/home/lizh639/tb2-hld-v8-random5-20261201-r1');folder=root/'maintenance/db-preflight-retry1';folder.mkdir(parents=True,exist_ok=True)
payload=json.load(sys.stdin);script=folder/'retry.py'
assert not script.exists(),'Already scheduled'
script.write_text(payload['source'])
with (folder/'supervisor.log').open('x') as log:
 p=subprocess.Popen([str(root/'venv/bin/python'),str(script)],stdin=subprocess.PIPE,stdout=log,stderr=log,start_new_session=True)
 p.stdin.write(json.dumps({'key':payload['key']}).encode());p.stdin.close()
 print(json.dumps({'scheduled':True,'pid':p.pid,'task':'db-wal-recovery','waits_for_original_queue':True,'max_preflight_retries':1}))
'''
cmd="python3 -c \"import base64;exec(base64.b64decode('"+base64.b64encode(launch.encode()).decode()+"'))\""
key=(Path(__file__).resolve().parents[2]/'.runtime-secrets/taotoken-evolution-20261123.key').read_text().strip()
r=subprocess.run(['ssh','-T','-o','BatchMode=yes','-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236',cmd],input=json.dumps({'source':remote,'key':key}),capture_output=True,text=True,timeout=60)
print(r.stdout);print(r.stderr.replace(key,'[redacted]')[-1500:]);r.check_returncode()
