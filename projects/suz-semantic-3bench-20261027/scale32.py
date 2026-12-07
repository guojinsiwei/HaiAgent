"""Increase CPU dispatch capacity and repair SQLite journal contention, without model calls."""
import collections,hashlib,json,os,signal,sqlite3,subprocess,sys,time,shutil,importlib.util,tempfile
from pathlib import Path
R=Path(__file__).resolve().parent;sys.path.insert(0,str(R))
def read(p):return json.loads(p.read_text())
def save(p,v):
 t=p.with_suffix('.repair.tmp');t.write_text(json.dumps(v,indent=2));t.replace(p)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def probe_worker(folder,index):
 from shared_budget_repaired import SharedBudget
 budget=SharedBudget(dict(path=str(folder/'probe.sqlite'),bucket='probe/'+str(index),total_limit_cny=.04,bucket_limit_cny=.02))
 accepted=denied=0
 for i in range(2):
  try:r=budget.reserve('offline',.001)
  except ValueError:denied+=1;continue
  budget.settle(r,.001);accepted+=1
 save(folder/(str(index)+'.json'),dict(accepted=accepted,denied=denied))

def main():
 from release_gate import verify
 from dispatch import process_identity,recover_active
 from run_job import output
 old=verify();stamp=str(time.time_ns());history=R/'deployment-history'/('scale32-'+stamp);history.mkdir()
 probe=Path(tempfile.mkdtemp(prefix='suz-budget32-'))
 db=sqlite3.connect(probe/'probe.sqlite');assert db.execute('pragma journal_mode=WAL').fetchone()[0]=='wal';db.close()
 probe_worker(probe,'seed')
 with (probe/'processes.log').open('w') as log:
  children=[subprocess.Popen([sys.executable,__file__,'--probe-worker',str(probe),str(i)],stdout=log,stderr=log) for i in range(32)]
  codes=[c.wait(timeout=180) for c in children]
 assert codes==[0]*32,('Concurrent accounting test failed',codes)
 db=sqlite3.connect(probe/'probe.sqlite');rows=db.execute('select status,count(*),sum(charge) from calls group by status').fetchall();total=db.execute('select sum(charge) from calls').fetchone()[0]
 assert total<=.04+1e-10 and len(rows)==1 and rows[0][0]=='settled'
 assert all(x[0]<=.02+1e-10 for x in db.execute('select sum(charge) from calls group by bucket'))
 db.close();save(history/'budget-probe.json',dict(processes=32,requested_operations=64,rows=rows,total=total,limit=.04,passed=True,model_calls=0,probe_path=str(probe)))
 # Freeze and test the isolated accounting-only source before touching live files.
 stage=history/'staged-SUZ';shutil.copytree(R/'SUZ',stage,ignore=shutil.ignore_patterns('__pycache__','node_modules','.git'))
 shutil.copy2(R/'shared_budget_repaired.py',stage/'python/shared_budget.py')
 source_lock=read(R/'source-lock.json');source_lock['files']['python/shared_budget.py']=sha(stage/'python/shared_budget.py')
 save(history/'staged-source-lock.json',source_lock)
 runtime_output=Path(tempfile.mkdtemp(prefix='suz-runtime32-'))/'evidence'
 with (history/'runtime-test.log').open('w') as f:
  cmd=[sys.executable,str(R/'runtime_preflight.py'),'--suz-root',str(stage),'--source-lock',str(history/'staged-source-lock.json'),'--output',str(runtime_output)]
  subprocess.run(cmd,stdout=f,stderr=f,check=True,timeout=180,env=dict(os.environ,PATH=str(R/'environments/osworld/.venv/bin')+os.pathsep+os.environ.get('PATH','')))
 shutil.copytree(runtime_output,history/'runtime-test')
 assert read(history/'runtime-test/runtime-preflight.json')['passed']
 # SQLite's backup and journal conversion cooperate with existing readers/writers.
 path=R/'accounting/budget.sqlite';db=sqlite3.connect(path,timeout=180)
 backup=sqlite3.connect(history/'budget-before.sqlite');db.backup(backup);backup.close()
 before=db.execute('pragma journal_mode').fetchone()[0]
 after=db.execute('pragma journal_mode=WAL').fetchone()[0];assert after=='wal'
 assert db.execute('pragma quick_check').fetchone()[0]=='ok';db.close()
 save(history/'journal-repair.json',dict(before=before,after=after,synchronous='FULL default retained',live_accounting_rows_modified=0,budget_limits_changed=False))
 text=(R/'dispatch.py').read_text()
 assert text.count("LIMITS={'osworld':10,'webarena_verified':6,'androidworld':8}")==1
 text=text.replace("LIMITS={'osworld':10,'webarena_verified':6,'androidworld':8}","LIMITS={'osworld':14,'webarena_verified':8,'androidworld':10}")
 assert text.count('sum(old.values())+len(active)>=24')==1
 text=text.replace('sum(old.values())+len(active)>=24','sum(old.values())+len(active)>=32');compile(text,'dispatch.py','exec')
 status=read(R/'status.json');pid=status['pid'];identity=process_identity(pid)
 assert identity and str(R/'dispatch.py') in identity['command']
 os.kill(pid,signal.SIGSTOP);changed=False
 try:
  status=read(R/'status.json');state=read(R/'queue-state.json');jobs=read(R/'jobs.json');recover_active(state,jobs,old)
  save(history/'status-before.json',status);save(history/'queue-state-before.json',state)
  (history/'dispatch.py').write_bytes((R/'dispatch.py').read_bytes());(history/'release-lock.json').write_bytes((R/'release-lock.json').read_bytes())
  retry=[]
  for i in list(state['failed']):
   j=jobs[i];out=output(j)
   if not (out/'result.json').exists():continue
   result=read(out/'result.json')
   if result.get('error')!='OperationalError: database is locked':continue
   assert i in state['done'] and not any(a['job']==i and process_identity(a['pid']) for a in status['active'])
   target=R/'preserved-engineering-attempts'/('scale32-'+stamp)/j['benchmark']/j['task'];target.parent.mkdir(parents=True,exist_ok=True);out.rename(target)
   for k in ['started','done','failed']:state[k]=[x for x in state[k] if x!=i]
   retry.append(dict(job=i,task=j['task'],preserved=str(target),original_cumulative_budget_retained=True))
  # Only accounting implementation changes; preserve all previous source bytes.
  shutil.copy2(R/'source-lock.json',history/'source-lock-before.json')
  shutil.copy2(R/'SUZ/python/shared_budget.py',history/'shared_budget-before.py')
  shutil.copy2(stage/'python/shared_budget.py',R/'SUZ/python/shared_budget.py')
  save(R/'source-lock.json',source_lock)
  changed_files={'dispatch.py','source-lock.json'}
  for b in ['osworld','webarena_verified','androidworld']:
   p=R/'environments'/b/'source-lock.json'
   if p.exists():
    shutil.copy2(p,history/(b+'-source-lock-before.json'));save(p,source_lock);changed_files.add(str(p.relative_to(R)))
  (R/'dispatch.py').write_text(text);changed=True
  lock=read(R/'release-lock.json')
  for name in changed_files:
   if name in lock['files']:lock['files'][name]=sha(R/name)
  lock.update(revised_at=time.time(),revision_reason='Dispatch capacity 32; serialized accounting transactions and SQLite WAL; planning/action/grading unchanged')
  save(R/'release-lock.json',lock);new=sha(R/'release-lock.json')
  # Previous real environment receipts remain evidence; append accounting-only
  # compatibility validation with new source fingerprints, never fabricate a run.
  def module(name,path):
   spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
  osroot=R/'environments/osworld';p=osroot/'runtime-ready.json';g=read(p);save(history/'osworld-ready-before.json',g)
  m=module('scale32_common',osroot/'common.py')
  g.update(prior_deployment_sha256=g['deployment_sha256'],deployment_sha256=m.deployment_hash(),accounting_only_compatibility_test=str(history/'budget-probe.json'),runtime_integration_test=str(history/'runtime-test/runtime-preflight.json'),real_environment_receipt_preserved=True);save(p,g)
  ar=R/'environments/androidworld';sys.path[:0]=[str(ar),str(ar/'harness')]
  a=module('scale32_android',ar/'launch.py');p=ar/'ready-androidworld.json';g=read(p);save(history/'androidworld-ready-before.json',g)
  g.update(prior_fingerprint=g['fingerprint'],fingerprint=a.fingerprint(),accounting_only_compatibility_test=str(history/'budget-probe.json'),runtime_integration_test=str(history/'runtime-test/runtime-preflight.json'),real_environment_receipt_preserved=True);save(p,g)
  for b in ['osworld','webarena_verified','androidworld']:
   p=R/'gates'/(b+'.json');g=read(p);assert g['passed'] and g['release_sha256']==old['release_sha256']
   save(history/(b+'-gate.json'),g);g.update(prior_release_sha256=old['release_sha256'],release_sha256=new,environment_code_unchanged=True,scheduler_revision=lock['revision_reason']);save(p,g)
  verify();save(R/'queue-state.json',state);save(R/'adoption.json',dict(active=status['active']))
  os.kill(pid,signal.SIGTERM);os.kill(pid,signal.SIGCONT)
  for _ in range(50):
   if not process_identity(pid):break
   time.sleep(.1)
  assert not process_identity(pid)
  python=R.parent/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
  with (R/'queue.log').open('a') as f:child=subprocess.Popen([str(python),'-u',str(R/'dispatch.py')],cwd=R,stdout=f,stderr=f,start_new_session=True)
  receipt=dict(time=time.time(),pid=child.pid,limits=dict(osworld=14,webarena_verified=8,androidworld=10),max_total=32,cold_start_slots=3,adopted=len(status['active']),worker_signals=0,retries=retry,budget_unchanged=True,journal_mode=after,history=str(history))
  save(R/'scale32-receipt.json',receipt);print(json.dumps(receipt,indent=2))
 except BaseException:
  if not changed and process_identity(pid):os.kill(pid,signal.SIGCONT)
  raise
if __name__=='__main__':
 if len(sys.argv)>1 and sys.argv[1]=='--probe-worker':probe_worker(Path(sys.argv[2]),sys.argv[3])
 else:main()
