"""Authorized new attempts, original jobs/results and unknown charges preserved."""
import json,sys,time,hashlib,subprocess,fcntl,os
from pathlib import Path
ROOT=Path(__file__).resolve().parent
CONFIG=json.loads((ROOT/'recovery-20261126-plan.json').read_text())
sys.path.insert(0,str(ROOT))
def save(name,value):
 p=ROOT/name;p.parent.mkdir(parents=True,exist_ok=True);t=p.with_name(p.name+'.tmp');t.write_text(json.dumps(value,indent=2));t.replace(p)
def flight_info(env,config):
 # This task's native metric compares only the active URL. Read the actual
 # existing page; do not navigate or inject the expected URL into observation.
 from desktop_env.evaluators.getters.chrome import get_active_url_from_accessTree,sync_playwright
 url=get_active_url_from_accessTree(env,config)
 if not isinstance(url,str) or not url.startswith('http'):raise RuntimeError('Missing actual active URL')
 with sync_playwright() as p:
  browser=p.chromium.connect_over_cdp(f'http://{env.vm_ip}:{env.chromium_port}')
  matches=[page for context in browser.contexts for page in context.pages if page.url.rstrip('/')==url.rstrip('/')]
  if not matches:raise RuntimeError('No existing page matches active URL')
  page=matches[0];return dict(title=page.title(),url=page.url,content=page.content())
def worker(job):
 module=__import__(CONFIG['adapter']);module.configure()
 original=module.wz7_env.create_desktop
 def prepare(task,out):
  try:env=original(task,out)
  except Exception as exc:
   save(str(Path(job['out'])/'setup-error-detail.json'),dict(error=type(exc).__name__,detail=str(exc)));raise
  if task['id']=='a96b564e-dbe9-42c3-9ccf-b4498073438a':
   assert task['evaluator']['func']=='is_expected_active_tab'
   assert task['evaluator']['expected']['rules']['type']=='url'
   env.env.result_getter=flight_info
   save(str(Path(job['out'])/'getter-repair.json'),dict(scope='active_tab_info',source='existing page matched to actual accessibility URL',metric_unchanged=True))
  return env
 module.wz7_env.create_desktop=prepare
 module.one_job(job)
def coordinator():
 with (ROOT/'recovery-20261126.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  results={};mapping={};halt=False
  # Sequential first pass contains supplier outages instead of fanning them out.
  for index,item in enumerate(CONFIG['jobs']):
   job=item['job'];out=ROOT/job['out'];intent=ROOT/'recovery-20261126-jobs'/f'{index:03d}.json'
   if (ROOT/'USER-STOP').exists():raise RuntimeError('User stop')
   if not intent.exists():
    save(str(intent.relative_to(ROOT)),job)
    with (ROOT/'recovery-20261126.log').open('a') as log:
     proc=subprocess.Popen([sys.executable,'-Bu',__file__,'--one',str(intent)],stdout=log,stderr=subprocess.STDOUT)
     save('recovery-20261126-status.json',dict(state='running',index=index,total=len(CONFIG['jobs']),worker_pid=proc.pid,at=time.time()))
     proc.wait()
   grade=json.loads((out/'grade.json').read_text()) if (out/'grade.json').exists() else {}
   valid=grade.get('status')=='graded' and grade.get('wz7_cleanup_verified') is True
   results[item['original']]=dict(replacement=job['out'],valid=valid,status=grade.get('status'),score=grade.get('score'))
   if valid:mapping[item['original']]=job['out']
   save('recovery-20261126-results.json',results)
   if grade.get('status')=='model_error' or not grade.get('wz7_cleanup_verified'):
    halt=True;break
  save('recovery-20261126-status.json',dict(state='blocked' if halt else 'completed',results=results,at=time.time()))
  save('recovery-20261126-effective-map.json',mapping)
  if CONFIG['adapter']=='runner' and len(mapping)==len(CONFIG['jobs']):
   old=ROOT/'training-recovery-map.json';prior=json.loads(old.read_text()) if old.exists() else {}
   if old.exists():save('recovery-20261126-prior-map.json',prior)
   save('training-recovery-map.json',{**prior,**mapping})
   # Selected historical rounds stay selected; fill coverage, then frozen test.
   import training72_control
   m=training72_control.load();m.main()
  elif CONFIG['adapter']=='regression':
   summary={}
   for arm in ['v4','v5']:
    rows=[]
    for p in (ROOT/'test'/arm).glob('*/attempt-001/grade.json'):
     key=str(p.parent.relative_to(ROOT));q=ROOT/mapping[key]/'grade.json' if key in mapping else p
     d=json.loads(q.read_text())
     if d.get('status')=='graded':rows.append(d)
    summary[arm]=dict(valid=len(rows),success=sum(d['score']==1 for d in rows),project_tokens=sum(d['project_tokens'] for d in rows))
   save('recovery-20261126-test-summary.json',summary)
if __name__=='__main__':
 if '--one' in sys.argv:worker(json.loads(Path(sys.argv[-1]).read_text()))
 else:coordinator()
