"""A continuation coordinator; one isolated process owns each GUI episode."""
import argparse,copy,fcntl,json,os,subprocess,sys,time
from contextlib import nullcontext
from pathlib import Path

def read(p):return json.loads(Path(p).read_text())
def write(p,d):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);q=p.with_name(p.name+'.'+str(os.getpid())+'.tmp');q.write_text(json.dumps(d,indent=2));q.replace(p)
def main(args):
 root=args.root.resolve();settings=read(root/'settings.json');base=Path(settings['adapter_root'])
 sys.path[:0]=[str(root),*settings['pythonpath']]
 from additive.prepare import verify_prepared
 from additive.config import validate_config
 from additive.experiment import _run_owned,run_training_stream,run_heldout,EpisodeEvaluator
 from additive.evolution import Registry
 from continuation import install_resume
 install_resume()
 if settings['ZH']:
  from additive.fragments import FragmentEvaluator as EpisodeEvaluator
 import engineering_recovery
 plan=verify_prepared(root/'prepared')
 cfg=validate_config({**read(root/'prepared'/(args.arm+'.json')),'allow_live':True})
 stop=lambda:any((p/n).exists() for p in [root,base] for n in ['USER-STOP.json','MAINTENANCE-HOLD.json'])
 if stop():raise RuntimeError('user_stop')
 active=[None]
 def clients(directory,purpose):
  directory=Path(directory)/'extension-v1'
  if settings['benchmark']=='webarena_lite':
   from rpc_client import BrokerClient
   factory=lambda:BrokerClient(read(base/'broker.json'),args.arm,str(directory))
  else:
   from additive.client import MeteredModelClient
   factory=lambda:MeteredModelClient(cfg,read(base/'transport.json'),directory)
  client=engineering_recovery.DeferredClient(factory,cfg,directory);active[0]=client;return client
 clients.live=True
 def environments(task):
  if settings['benchmark']=='cua_lite_osworld':
   from additive.cua_lite import CUALiteEnvironment
   return CUALiteEnvironment(task,max_steps=cfg['limits']['max_steps']+1)
  from lite_worker import create_environment
  return create_environment(base,task,args.arm,client=active[0])
 environments.live=True
 if args.mode=='episode':
  job=read(args.job);case=args.job.parent
  assert job['config']==cfg and job['source_sha256']==plan['source_sha256']
  assert job['task'] in plan['tasks']
  from cohort_boundary import guard as cohort_guard
  cohort_guard(job,case,plan,stop)
  if settings['benchmark']=='cua_lite_osworld':
   from admission import episode_slot
   guard=episode_slot(base,case,stop)
  else:guard=nullcontext()
  with guard:
   result=engineering_recovery.run_owned(_run_owned,cfg,clients,environments,job['task'],case,job['purpose'],job['version'],stop)
  write(case/'worker-result.json',result);return
 d=root/'arms'/args.arm;d.mkdir(parents=True,exist_ok=True)
 lock=(d/'coordinator.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 write(d/'coordinator.json',{'pid':os.getpid(),'at':time.time(),'source_sha256':plan['source_sha256'],'phase':'extension'})
 def isolated(config,client_factory,env_factory,task,case,purpose,version,stop_requested):
  if stop_requested():raise RuntimeError('user_stop')
  case=Path(case);case.mkdir(parents=True,exist_ok=False)
  write(case/'execution.json',{'config':config,'task':task,'purpose':purpose,'version':version,'source_sha256':plan['source_sha256']})
  with (case/'worker.log').open('x') as log:
   p=subprocess.Popen([sys.executable,'-u',str(Path(__file__).resolve()),'episode','--root',str(root),'--arm',args.arm,'--job',str(case/'execution.json')],stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
   write(case/'worker.json',{'pid':p.pid,'coordinator_pid':os.getpid(),'at':time.time()})
   deadline=time.monotonic()+config['limits']['max_seconds']+settings['provision_seconds']
   while p.poll() is None:
    marker=case/'admission-wait.json'
    if marker.exists() and read(marker).get('waiting'):deadline=time.monotonic()+config['limits']['max_seconds']+settings['provision_seconds']
    if stop_requested() or time.monotonic()>deadline:
     p.terminate()
     try:p.wait(timeout=10)
     except subprocess.TimeoutExpired:p.kill();p.wait()
     break
    time.sleep(.5)
  if (case/'worker-result.json').exists():return read(case/'worker-result.json')
  result={'task_id':task['task_id'],'arm':args.arm,'split':task['split'],'status':'paused' if stop_requested() else 'engineering_failure','official_score':None,'actual_requests':None,'actions':None,'cost':None,'version_id':version['version_id'],'error':'episode_process_exit_'+str(p.returncode)}
  write(case/'provisioning-result.json',result);return result
 evaluator=None
 if cfg['features']['task_memory'] or cfg['features']['workflow_evolution']:
  evaluator=EpisodeEvaluator(cfg,[t for t in plan['tasks'] if t['split'] in ('development','validation')],d/('evaluation-extension-'+str(time.time_ns())),clients,environments,stop_requested=stop,episode_runner=isolated)
 train=[t for t in plan['tasks'] if t['split']=='train']
 report=run_training_stream(cfg,train,d/'train',clients,environments,evaluator=evaluator,learning_every=4 if settings['ZH'] else 8,stop_requested=stop,resume=True,concurrency=4,episode_runner=isolated)
 if report['status']=='completed' and not stop():
  run_heldout(cfg,[t for t in plan['tasks'] if t['split']=='heldout'],d/'heldout',clients,environments,registry=Registry(d/'train/registry',cfg),stop_requested=stop,concurrency=4,episode_runner=isolated,replay_manifest={'schema_version':1,'retained':{}})
 write(d/'exit.json',{'pid':os.getpid(),'at':time.time(),'status':report['status']})
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('mode',choices=['arm','episode']);p.add_argument('--root',type=Path,required=True);p.add_argument('--arm',required=True);p.add_argument('--job',type=Path);main(p.parse_args())
