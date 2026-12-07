"""Finite thirty-task CPU experiment, no GPT scheduling and no automatic replay."""
import fcntl,hashlib,importlib.util,json,math,os,pathlib,subprocess,sys,time
N=pathlib.Path(__file__).resolve().parent;H=N/'environments/androidworld'
PY=N.parent/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
def save(p,x):
 tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(x,ensure_ascii=False,indent=2));tmp.replace(p)
lock=(N/'parallel.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
assert not (N/'launch-receipt.json').exists(),'Already launched'
assert read(N/'experiment.json')['total_budget_cny']==240
sys.path[:0]=[str(H),str(H/'harness')]
spec=importlib.util.spec_from_file_location('new_launcher',H/'launch.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
gate=read(H/'ready-androidworld.json');assert gate.get('passed') and gate['fingerprint']==module.fingerprint()
tasks=read(H/'task-manifest.json')['tasks'];assert len(tasks)==30
assert not (N/'accounting/provider-stop.json').exists()
logs=N/'logs';logs.mkdir(exist_ok=True);active={};finished=[];started=time.time()
for i,row in enumerate(tasks):
 log=(logs/(str(i).zfill(2)+'.log')).open('w')
 proc=subprocess.Popen([str(PY),'-u',str(H/'launch.py'),'--task',row['path']],cwd=H,
  env=dict(os.environ,CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1'),
  stdout=log,stderr=log,start_new_session=True)
 active[i]=(proc,log,row)
save(N/'launch-receipt.json',dict(time=started,pid=os.getpid(),launched=30,parallel_capacity=30,boot_slots=3,
 total_budget_cny=240,task_budget_cny=8,cpu_only=True,gpt_scheduler=False,preflight=gate))
while active:
 for i,(proc,handle,row) in list(active.items()):
  if proc.poll() is None:continue
  handle.close();out=H/'runs/androidworld/suz'/row['id'];result=read(out/'result.json');deployment=read(out/'deployment.json')
  score=result.get('official_score');error=result.get('error') or result.get('grading_error') or deployment.get('error')
  finished.append(dict(index=i,task=row['id'],exit_code=proc.returncode,official_score=score,error=error,
   agent_status=result.get('agent_status'),model_requests=result.get('model_requests'),accounted_cny=result.get('accounted_cny'),time=time.time()))
  del active[i]
 phases=[]
 for i,(p,_,row) in active.items():
  out=H/'runs/androidworld/suz'/row['id'];w=read(out/'worker-status.json')
  phases.append(dict(index=i,task=row['id'],pid=p.pid,stage=w.get('stage','waiting_for_boot'),has_controller=(out/'controller.json').exists()))
 save(N/'status.json',dict(time=time.time(),stage='running' if active else 'finished',planned=30,launched=30,
  active=phases,finished=finished,scored=sum(isinstance(x['official_score'],(int,float)) for x in finished),
  passed=sum(isinstance(x['official_score'],(int,float)) and x['official_score']>=1 for x in finished),
  engineering=sum(bool(x['error']) for x in finished),provider_hold=read(N/'accounting/provider-stop.json'),
  cpu_only=True,total_budget_cny=240,task_budget_cny=8,gpt_scheduler=False,automatic_reruns=False))
 if active:time.sleep(10)
