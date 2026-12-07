"""Bounded native preflight and fresh recovery attempts, preserving original grades."""
import argparse,json,sys,time,traceback,subprocess,os,hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor,as_completed
import fcntl
import parallel_test_queue as parallel
from random_recovery_queue import scoped_write,check_stop
c=parallel.c
ROOT=Path(__file__).resolve().parent
FLIGHT='a96b564e-dbe9-42c3-9ccf-b4498073438a'

def install_getter(task):
 if task!=FLIGHT:return
 sys.path.insert(0,'/data/share/lizh639/frozen-baselines-20261109/os_environment/OSWorld')
 import desktop_env.evaluators.getters as getters
 import desktop_env.evaluators.getters.chrome as chrome
 def existing_tab(env,config):
  url=chrome.get_active_url_from_accessTree(env,config)
  if not isinstance(url,str):raise RuntimeError('No observed active tab URL')
  with chrome.sync_playwright() as playwright:
   browser=playwright.chromium.connect_over_cdp(f'http://{env.vm_ip}:{env.chromium_port}')
   try:
    from urllib.parse import urlsplit
    def normalized(value):
     u=urlsplit(value);host=(u.hostname or '').lower();host=host[4:] if host.startswith('www.') else host
     return (u.scheme,host,u.port,u.path or '/',u.query,u.fragment)
    matches=[p for context in browser.contexts for p in context.pages if normalized(p.url)==normalized(url)]
    if not matches:raise RuntimeError('Observed active tab not found in CDP')
    page=matches[-1]
    if page.evaluate('document.readyState') not in ('interactive','complete') or not page.locator('body').count():raise RuntimeError('Active document not ready')
    return {'title':page.title(),'url':page.url,'content':page.content()}
   finally:browser.close()
 chrome.get_active_tab_info=getters.get_active_tab_info=existing_tab

def probe(task):
 out=ROOT/'repair-12-flight'/('verified-'+task);out.mkdir(exist_ok=False);env=None;record={'task':task,'model_calls':0,'ready':False}
 try:
  install_getter(task)
  raw=next(x['task'] for x in c.read(ROOT/'plan.json')['tasks'] if x['uuid']==task)
  env=parallel.wz7_env.create_desktop(raw,out)
  if task==FLIGHT:
   import desktop_env.evaluators.getters.chrome as chrome
   result=chrome.get_active_tab_info(env,{'goto_prefix':'https://'})
   assert result['url'].startswith('https://') and result['content'];record['getter_no_navigation_verified']=True
  record['ready']=True
 except BaseException as exc:record.update(error=str(exc),traceback=traceback.format_exc())
 finally:
  if env:
   try:env.close();record['cleanup_verified']=True
   except BaseException as exc:record['cleanup_error']=str(exc);record['ready']=False
  c.write(out/'VERIFIED.json',record)
 return record

def main():
 manifest=c.read(ROOT/'repair-12/manifest.json')
 with (ROOT/'flight-recovery.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);c.check_stop();results={};readiness={}
  c.write(ROOT/'status.json',{'state':'repair_preflight','pid':os.getpid(),'at':time.time(),'entry':__file__})
  def preflight(task):
   with (ROOT/'repair-12-flight'/('verified-'+task+'.log')).open('x') as log:p=subprocess.run([sys.executable,'-Bu',__file__,'--probe',task],stdout=log,stderr=subprocess.STDOUT,timeout=2000)
   return c.read(ROOT/'repair-12-flight'/('verified-'+task)/'VERIFIED.json')
  with ThreadPoolExecutor(max_workers=4) as pool:
   futures={pool.submit(preflight,tid):tid for tid in sorted({x['task'] for x in manifest['jobs']})}
   for future in as_completed(futures):
    task=futures[future]
    try:readiness[task]=future.result()
    except Exception as exc:readiness[task]={'ready':False,'error':str(exc)}
    c.write(ROOT/'repair-12/readiness.json',readiness)
  jobs=[row for row in manifest['jobs'] if readiness[row['task']]['ready']]
  graphs=c.read(ROOT/'frozen-graphs.json')
  c.write(ROOT/'status.json',{'state':'repair_running','pid':os.getpid(),'at':time.time(),'eligible':len(jobs),'waiting':len(manifest['jobs'])-len(jobs),'entry':__file__})
  with ThreadPoolExecutor(max_workers=15) as pool:
   futures={pool.submit(c.episode,row['task'],parallel.Graph.from_dict(graphs[row['arm']]),'test',row['out']):row for row in jobs}
   for future in as_completed(futures):
    row=futures[future]
    try:future.result();results[row['out']]='graded'
    except Exception as exc:results[row['out']]=str(exc)
    c.write(ROOT/'repair-12/progress.json',{'at':time.time(),'results':results,'readiness':readiness})
  c.write(ROOT/'status.json',{'state':'repair_finished','at':time.time(),'results':results,'waiting':[x for x in manifest['jobs'] if not readiness[x['task']]['ready']]})

if __name__=='__main__':
 c.__file__=__file__;c.metered=parallel.metered;c.write=scoped_write;c.check_stop=check_stop
 parser=argparse.ArgumentParser();parser.add_argument('--one');parser.add_argument('--probe');args=parser.parse_args()
 if args.one:
  install_getter(c.read(args.one)['task']);c.one(args.one)
 elif args.probe:probe(args.probe)
 else:main()
