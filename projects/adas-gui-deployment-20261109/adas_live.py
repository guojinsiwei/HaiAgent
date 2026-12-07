"""Full evolution pool, seven ADAS seeds, twenty new candidates, three repeats."""
import argparse,collections,concurrent.futures,fcntl,hashlib,importlib.util,json,os,subprocess,sys,time,traceback
from pathlib import Path
from live_runtime import ROOT,FIXED,SOURCE,read,write,episode,LiveModel
sys.path.insert(0,str(SOURCE))
from adapters.adas_gui.search import MetaAgentSearch
PY='/data/share/lizh639/suz-osworld20-20261023/.venv/bin/python'
ENTRY=Path(__file__).resolve()
def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def stop():return any((ROOT/n).exists() for n in ['USER-STOP.json','MAINTENANCE-HOLD.json'])
def verify():
 for rel,h in read(ROOT/'source-lock.json')['files'].items():assert digest(ROOT/rel)==h,rel
 for path,h in read(ROOT/'source-lock.json').get('external_files',{}).items():assert digest(path)==h,path
 for b,info in read(ROOT/'config.json')['splits'].items():assert digest(FIXED/'splits'/b/'manifest.json')==info['manifest_sha256']

class EvaluationInterrupted(RuntimeError):pass
class Evaluator:
 def __init__(self,bench,run):self.bench,self.run=bench,run
 def __call__(self,code,candidate_id,split='opt'):
  manifest=read(FIXED/'splits'/self.bench/'manifest.json')
  rows=[x for x in manifest['tasks'] if x['split']==('evolution' if split=='opt' else 'test')]
  rows.sort(key=lambda x:hashlib.sha256(('common-evolution-42:'+self.bench+':'+x['id']).encode()).hexdigest())
  repeats=3 if split=='opt' else 1
  jobs=[(row,repeat) for repeat in range(repeats) for row in rows]
  area=self.run/'evaluations'/candidate_id/hashlib.sha256(code.encode()).hexdigest()[:20]/split;area.mkdir(parents=True,exist_ok=True)
  cp=area/'code.py'
  if cp.exists():assert cp.read_text()==code
  else:cp.write_text(code,encoding='utf-8')
  launch=area/'launch.json'
  if launch.exists():raise EvaluationInterrupted('Existing evaluation preserved; reconcile pending/unknown effects before a new launch')
  write(launch,{'at':time.time(),'tasks':len(rows),'repeats':repeats,'split':split,'code_sha256':digest(cp),'concurrency':4})
  pending=[];waiting=[];active={};results=[];blocked=None
  for row,repeat in jobs:
   if self.bench=='webarena_verified' and not set(row['sites'])<={'shopping','shopping_admin','reddit','gitlab'}:
    waiting.append({'task_id':row['id'],'repeat':repeat,'reason':'site_dependency','sites':row['sites']})
   else:pending.append((row,repeat))
  while pending or active:
   if not stop() and blocked is None:
    for row,repeat in list(pending):
     if len(active)>=4:break
     c=area/('repeat-'+str(repeat))/row['id'];assert not c.exists(),'existing attempt: no automatic replay';c.mkdir(parents=True)
     job={'benchmark':self.bench,'row':row,'repeat':repeat,'candidate_id':candidate_id,'split':split,'code_file':str(cp),'code_sha256':digest(cp)}
     write(c/'execution.json',job);log=(c/'worker.log').open('x')
     proc=subprocess.Popen([PY,'-u',str(ENTRY),'episode','--job',str(c/'execution.json')],stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
     write(c/'worker.json',{'at':time.time(),'pid':proc.pid,'coordinator_pid':os.getpid()});active[str(c)]=(proc,log,job);pending.remove((row,repeat));time.sleep(2)
   for key,(proc,log,job) in list(active.items()):
    if proc.poll() is None:continue
    log.close();c=Path(key);p=c/'search-result.json';v=read(p) if p.exists() else None
    write(c/'completion.json',{'at':time.time(),'exit_code':proc.returncode,'has_result':v is not None})
    if v is None or v['status'] in ['engineering_failure','budget_skip','paused']:
     blocked=(v or {}).get('error','episode process exit without a result')
    else:results.append(v)
    active.pop(key)
   write(area/'progress.json',{'at':time.time(),'active':[{'case':k,'pid':v[0].pid} for k,v in active.items()],'completed':len(results),'pending':len(pending),'waiting_dependency':waiting,'blocked':blocked})
   if not active and (stop() or blocked is not None):break
   time.sleep(1)
  write(area/'results.json',results)
  if stop() or blocked or waiting or pending:
   write(area/'paused.json',{'at':time.time(),'blocked':blocked,'waiting_dependency':waiting,'unstarted':len(pending),'completed':len(results),'no_partial_fitness_published':True})
   raise EvaluationInterrupted(str(blocked or 'dependency/user-stop boundary; partial rows retained without fitness'))
  assert len(results)==len(jobs)
  return results

def run_episode(jobpath):
 job=read(jobpath);c=Path(jobpath).parent;assert digest(job['code_file'])==job['code_sha256'];code=Path(job['code_file']).read_text()
 result=episode(job['benchmark'],job['row'],code,c,'optimization' if job['split']=='opt' else 'test')
 score=result.get('official_score');status=result['status'];candidate=result.get('candidate_outcome',{})
 if status=='completed' and candidate.get('status')=='program_error':status='program_error'
 row={'episode_id':str(c.relative_to(ROOT)),'candidate_id':job['candidate_id'],'task_id':job['row']['id'],'repeat':job['repeat'],'split':job['split'],
  'status':status,'score':score,'tokens':result.get('actual_tokens',0),'cost_cny':result.get('actual_cost_cny',0),'code_sha256':job['code_sha256'],'synthetic':False,
  'official_result':str(c/'result.json')}
 if candidate.get('error_kind'):row.update(error_kind=candidate['error_kind'],error=candidate.get('error'))
 if result.get('error'):row['error']=result['error']
 write(c/'search-result.json',row)

def run_benchmark(bench):
 run=ROOT/'runs'/bench;run.mkdir(parents=True,exist_ok=True)
 lock=(run/'optimizer.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 assert not (run/'launch.json').exists(),'Existing launch; no automatic replay/resume'
 write(run/'launch.json',{'at':time.time(),'pid':os.getpid(),'new_candidates':20,'initial_designs':7,'repeats':3,'protocol':'full evolution set; final valid candidate; no independent selection'})
 model=LiveModel(bench,run/'meta','meta','optimization',meta=True)
 try:
  search=MetaAgentSearch(model,Evaluator(bench,run),run/'search',{'new_candidates':20,'debug_max':3})
  archive=search.optimize();assert archive
  selected=archive[-1];frozen=run/'frozen';frozen.mkdir(exist_ok=False)
  (frozen/'code.py').write_text(selected['code'],encoding='utf-8')
  write(frozen/'manifest.json',{'at':time.time(),'candidate_id':selected['candidate_id'],'code_sha256':digest(frozen/'code.py'),'selection':'last_valid_evaluated_candidate','test_feedback_used':False,'archive_size':len(archive)})
  write(run/'status.json',{'at':time.time(),'stage':'frozen_test','candidate_id':selected['candidate_id']})
  rows=Evaluator(bench,run)(selected['code'],selected['candidate_id'],split='test')
  write(run/'completion.json',{'at':time.time(),'status':'completed','test_tasks':len(rows),'successes':sum(x['score']==1 for x in rows),'candidate_id':selected['candidate_id']})
 except BaseException as e:
  write(run/'status.json',{'at':time.time(),'stage':'blocked','error':type(e).__name__+': '+str(e)[:1000],'original_effects_preserved':True,'automatic_replay':False})
  write(run/'failure.json',{'traceback':traceback.format_exc()})
 finally:model.close()

def main(a):
 verify()
 if a.mode=='episode':run_episode(a.job);return
 if a.mode=='benchmark':run_benchmark(a.benchmark);return
 assert not stop();assert read(ROOT/'preflight.json')['passed']
 lock=(ROOT/'driver.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 assert not (ROOT/'launch.json').exists(),'existing driver'
 processes={}
 for bench in ['osworld_verified','webarena_verified']:
  log=(ROOT/(bench+'.log')).open('x');p=subprocess.Popen([PY,'-u',str(ENTRY),'benchmark','--benchmark',bench],stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True);log.close();processes[bench]=p
 write(ROOT/'launch.json',{'at':time.time(),'pid':os.getpid(),'workers':{b:p.pid for b,p in processes.items()},'per_benchmark_concurrency':4,'benchmarks_independent':True})
 while any(p.poll() is None for p in processes.values()):
  write(ROOT/'driver-status.json',{'at':time.time(),'workers':{b:{'pid':p.pid,'exit_code':p.poll()} for b,p in processes.items()}});time.sleep(3)
 write(ROOT/'completion.json',{'at':time.time(),'workers':{b:p.returncode for b,p in processes.items()}})
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('mode',choices=['driver','benchmark','episode']);p.add_argument('--benchmark');p.add_argument('--job');main(p.parse_args())
