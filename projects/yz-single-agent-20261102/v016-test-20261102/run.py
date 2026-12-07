import os,json,subprocess,time,concurrent.futures,fcntl
from pathlib import Path
R=Path(__file__).resolve().parent;PY='/data/share/lizh639/methods-form-repair-20261030/.venv/bin/python'
lock=(R/'run.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
assert not (R/'started.json').exists(),'no duplicate campaign'
plan=json.loads((R/'plan.json').read_text());(R/'started.json').write_text(json.dumps({'pid':os.getpid(),'time':time.time(),'plan':plan}))
jobs=[(c['id'],'primary') for c in plan['cases']]+[('verified-wrong-product','frozen-memory'),('android-no-effect','frozen-memory')];results=[];active={};held=False
def run(job):
 case,mode=job;out=R/'runs'/case/mode;out.mkdir(parents=True,exist_ok=True)
 with (out/'worker.log').open('w') as f:subprocess.run([PY,str(R/'worker.py'),case,mode],stdout=f,stderr=subprocess.STDOUT,timeout=380)
 return json.loads((out/'result.json').read_text())
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
 while jobs or active:
  while jobs and len(active)<4 and not held:
   job=jobs.pop(0);active[pool.submit(run,job)]=job
  (R/'status.json').write_text(json.dumps({'time':time.time(),'completed':len(results),'active':list(active.values()),'held':held,'records':results},indent=2))
  if not active:break
  done,_=concurrent.futures.wait(active,return_when=concurrent.futures.FIRST_COMPLETED)
  for future in done:
   job=active.pop(future)
   try:v=future.result()
   except BaseException as e:v={'id':job[0],'mode':job[1],'status':'harness_error','error':str(e),'ledger_closed':False}
   results.append(v);print(v['id'],v['mode'],v['status'],v.get('calls'),flush=True)
   if not v.get('ledger_closed') or v['status']=='harness_error':held=True
   if sum(v['status']=='protocol_or_transport_interruption' and v.get('ledger_closed') for v in results)>=2:held=True
   if False and v['status']=='gate_passed' and job[1]=='primary' and v['kind']=='feedback' and v['semantic']['experiences']:
    jobs.append((job[0],'memory'))
(R/'finished.json').write_text(json.dumps({'time':time.time(),'held':held,'records':results,'unstarted':jobs},indent=2))
