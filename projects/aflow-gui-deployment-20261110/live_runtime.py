"""Production AFlow broker: isolated candidates; trusted model and GUI services."""
import base64,copy,hashlib,importlib.util,io,json,math,os,queue,subprocess,sys,threading,time,types,uuid
from pathlib import Path
ROOT=Path(os.environ.get('AFLOW_LIVE_ROOT',Path(__file__).resolve().parent)).resolve()
FIXED=Path('/data/share/lizh639/frozen-baselines-20261109')
SOURCE=ROOT/'source'
sys.path.insert(0,str(SOURCE))
from common.budget import BudgetStop as BudgetExceeded
from common.isolation import validate_source
def validate_candidate(code):
 packet=json.loads(code);validate_source(packet["graph"],packet["prompt"])
sys.path.insert(0,str(FIXED/'releases/v3/runtime'))
from infra.runtime import MeteredClient,RunStop
sys.path.insert(0,str(SOURCE))

def read(p):return json.loads(Path(p).read_text())
def write(p,v):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);q=p.with_name(p.name+'.'+str(os.getpid())+'.tmp');q.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n');q.replace(p)
def append(p,v):
 with Path(p).open('a',encoding='utf-8') as f:f.write(json.dumps(v,ensure_ascii=False)+'\n');f.flush();os.fsync(f.fileno())
def fixed_module():
 os.environ['FIXED_BASELINE_ROOT']=str(FIXED)
 spec=importlib.util.spec_from_file_location('fixed_for_aflow',FIXED/'releases/v3/campaign.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
 return m

POLICY='''Use only screenshots and the supplied JSON GUI actions. No terminal, scripts, DOM, hidden files, evaluator or direct APIs.
Coordinates are absolute full-screen pixels. Supported action objects: click/double_click {x,y,button?}; drag {start:[x,y],end:[x,y]}; scroll {dx,dy}; type {text}; hotkey {keys:[...]}; wait {seconds:0..60}; finish {answer?}. Scroll deltas use wheel ticks: positive dy UP, negative dy DOWN, positive dx RIGHT.
Respond with one JSON object matching the requested schema. When an action is requested return the action object directly, for example {"type":"click","x":100,"y":100}; do not wrap it in an action field. Architecture-design schemas require modification, graph and prompt strings. Task completion is judged independently. Do not execute alternatives. For an infeasible OS task finish with answer={"status":"infeasible"}.'''
WEB_FINISH='''For Web tasks finish with an answer object containing task_type (RETRIEVE, MUTATE or NAVIGATE), status (SUCCESS, ACTION_NOT_ALLOWED_ERROR, PERMISSION_DENIED_ERROR, NOT_FOUND_ERROR, DATA_VALIDATION_ERROR or UNKNOWN_ERROR), retrieved_data (list for retrieval, otherwise null), error_details (null on success). Base this answer only on observations.'''

class JournalMeter(MeteredClient):
 def _complete_once(self,role,payload):
  append(self.path.parent/'model-requests.jsonl',{'id':len(self.calls)+1,'role':role,'payload':payload})
  return super()._complete_once(role,payload)

class LiveModel:
 budget=None
 def __init__(self,bench,directory,task_id,phase='optimization',meta=False):
  self.directory=Path(directory);self.directory.mkdir(parents=True,exist_ok=True);self.phase=phase;self.records=[];self.meta=meta
  cfg=fixed_module().model_config(bench,'aflow',task_id,self.directory)
  cfg['shared_budget']['bucket']='aflow-live-20261110/'+bench+'/'+str(self.directory.relative_to(ROOT))
  if meta:
   cfg.update(max_requests=200,max_seconds=7200,budget_cny=1000)
   cfg['shared_budget']['bucket_limit_cny']=1000
  write(self.directory/'model-config.json',cfg);self.meter=JournalMeter(cfg,self.directory)
 def complete(self,role,messages,images=None,response_schema=None,phase='optimization'):
  if not isinstance(role,str) or not isinstance(messages,list) or not all(isinstance(x,dict) and x.get('role') in ['system','user','assistant'] and isinstance(x.get('content'),str) for x in messages):raise ValueError('model messages require text content and a role')
  if sum(len(x['content']) for x in messages)>2_000_000:raise ValueError('model text exceeds bounded context')
  # Architecture calls can be days apart while real episodes are evaluated.
  # Their timer covers this model operation, never the intervening evaluations.
  if getattr(self,'meta',False):self.meter.start=time.monotonic()
  payload_messages=copy.deepcopy(messages)
  payload_messages.insert(0,{'role':'system','content':POLICY+'\nRequired response schema: '+json.dumps(response_schema or {'type':'object'})})
  if images:
   if not isinstance(images,list) or len(images)>16 or not all(isinstance(x,str) and x.startswith('data:image/') and ';base64,' in x for x in images):raise ValueError('images must be bounded inline image data')
   target=next((x for x in reversed(payload_messages) if x['role']=='user'),None)
   if target is None:target={'role':'user','content':''};payload_messages.append(target)
   content=target.get('content','');content=[{'type':'text','text':content}] if isinstance(content,str) else content
   target['content']=[*content,*[{'type':'image_url','image_url':{'url':image,'detail':'high'}} for image in images]]
  text=self.meter.complete('aflow/'+phase+'/'+role,{'model':'glm-5.3-flash','temperature':0,'reasoning_effort':'low','response_format':{'type':'json_object'},'messages':payload_messages})
  latest=list(self.meter.calls.values())[-1];usage=latest.get('usage',{})
  self.records.append({'phase':phase,'role':role,'tokens':usage.get('prompt_tokens',0)+usage.get('completion_tokens',0),'cost_cny':latest['charge_cny']})
  try:
   value=json.loads(text)
   return value if isinstance(value,dict) else {'invalid_model_object':text}
  except ValueError:return {'invalid_model_json':text}
 def close(self):
  if self.meter.shared:self.meter.shared.close()

class DockerProcess:
 """Popen surface consumed by the original RPC supervisor, backed by runc."""
 def __init__(self,args,*,directory,**kwargs):
  import docker
  self.directory=Path(directory);self.client=docker.from_env(timeout=60);self.closed=False
  name='aflow-candidate-'+uuid.uuid4().hex
  write(self.directory/'sandbox-intent.json',{'name':name,'at':time.time(),'create_posts':1,'start_posts':1})
  worker=ROOT/'runtime-worker.py';cfg=read(ROOT/'config.json')
  options=dict(name=name,command=['python','-I','-S','/worker.py'],entrypoint=None,stdin_open=True,tty=False,
   runtime='runc',network_mode='none',read_only=True,user='65534:65534',cap_drop=['ALL'],security_opt=['no-new-privileges:true'],
   mem_limit='512m',memswap_limit='512m',nano_cpus=1_000_000_000,pids_limit=32,ulimits=[docker.types.Ulimit(name='cpu',soft=30,hard=30)],
   tmpfs={'/tmp':'rw,noexec,nosuid,size=16m'},working_dir='/tmp',
   environment={'PYTHONDONTWRITEBYTECODE':'1','CUDA_VISIBLE_DEVICES':'','NVIDIA_VISIBLE_DEVICES':'void'},
   volumes={str(worker):{'bind':'/worker.py','mode':'ro'}},
   labels={'owner':'lizh639','experiment':ROOT.name,'purpose':'untrusted-aflow-candidate','case':str(self.directory)})
  try:self.container=self.client.containers.create(cfg['sandbox_image'],**options)
  except Exception:
   # One create POST only. Resolve its exact name with GET, or preserve the intent.
   self.container=self.client.containers.get(name)
   assert self.container.labels.get('case')==str(self.directory)
  write(self.directory/'sandbox.json',{'id':self.container.id,'name':name,'image':cfg['sandbox_image'],'network':'none','read_only':True,'memory_bytes':512*1024*1024,'pids_limit':32,'user':'65534:65534','mounts':['/worker.py:ro']})
  self.process=subprocess.Popen(['docker','start','--attach','--interactive',self.container.id],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',bufsize=1)
  self.stdin=self.process.stdin
  class BoundedOutput:
   def __iter__(self):return self
   def __next__(inner):
    line=self.process.stdout.readline(4_000_001)
    if not line:raise StopIteration
    return line
   def close(inner):self.process.stdout.close()
  self.stdout=BoundedOutput()
 def poll(self):return self.process.poll()
 def kill(self):
  self._cleanup()
  if self.process.poll() is None:self.process.kill()
 def wait(self,timeout=None):
  try:return self.process.wait(timeout=timeout)
  finally:self._cleanup()
 def _cleanup(self):
  if self.closed:return
  self.closed=True
  try:
   self.container.reload()
   if self.container.status=='running':self.container.stop(timeout=2)
   self.container.reload()
   if self.container.status not in ['running','restarting']:self.container.remove()
   write(self.directory/'sandbox-cleanup.json',{'at':time.time(),'status':'removed'})
  except Exception as e:write(self.directory/'sandbox-cleanup.json',{'at':time.time(),'status':'retained_for_exact_diagnosis','error':type(e).__name__})
  finally:self.client.close()

def isolated_runner(code,task,handler,timeout,directory,clock):
 validate_candidate(code)
 box=DockerProcess([],directory=directory)
 inbox=queue.Queue(maxsize=8);done=threading.Event()
 def reader():
  for line in box.stdout:
   while not done.is_set():
    try:inbox.put(line,timeout=.2);break
    except queue.Full:pass
  while not done.is_set():
   try:inbox.put(None,timeout=.2);break
   except queue.Full:pass
 thread=threading.Thread(target=reader,daemon=True);thread.start();start=clock();finished=False
 def send(value):box.stdin.write(json.dumps(value)+'\n');box.stdin.flush()
 try:
  send({'task':task,**json.loads(code)})
  while clock()-start<timeout:
   try:line=inbox.get(timeout=.2)
   except queue.Empty:continue
   if line is None:raise RuntimeError('Isolated workflow exited without completion')
   if len(line)>4_000_000:raise ValueError('Bounded IPC limit exceeded')
   request=json.loads(line)
   if request.get('event')=='done':
    if not finished:return {'status':'program_error','error':'Workflow returned without finish'}
    return {'status':'finished'}
   if request.get('event')=='error':return {'status':'program_error','error':request.get('detail','')}
   try:
    result=handler(request['method'],request.get('args',{}))
    if request['method']=='finish' or isinstance(result,dict) and result.get('finished'):finished=True
    send({'ok':True,'result':result})
   except BudgetExceeded as e:return {'status':'budget_stop','error':str(e)}
   except (ValueError,PermissionError) as e:send({'ok':False,'error':type(e).__name__,'detail':str(e)})
  return {'status':'timeout','error':'effective execution limit'}
 finally:
  done.set();box.kill();box.wait(timeout=5);thread.join(timeout=2)
  box.stdin.close();box.stdout.close()

def action_code(action,width,height):
 if not isinstance(action,dict):raise ValueError('action must be an object')
 kind=action.get('type')
 def point(x,y):
  if any(type(z) not in [int,float] or not math.isfinite(z) for z in [x,y]) or not 0<=x<width or not 0<=y<height:raise ValueError('coordinates outside screenshot')
  if 0<=x<=1 and 0<=y<=1 and any(z!=int(z) for z in [x,y]):
   x,y=round(x*width),round(y*height)
   if not 0<=x<width or not 0<=y<height:raise ValueError('coordinates outside screenshot')
  return round(x),round(y)
 if kind in ['click','double_click']:
  x,y=point(action.get('x'),action.get('y'));button=action.get('button','left')
  if button not in ['left','right','middle']:raise ValueError('invalid mouse button')
  return f'pyautogui.click({x}, {y}, clicks={2 if kind=="double_click" else 1}, button={button!r})'
 if kind=='drag':
  x,y=point(*action['start']);a,b=point(*action['end']);return f'pyautogui.moveTo({x}, {y})\npyautogui.dragTo({a}, {b}, duration=1)'
 if kind=='type':
  text=action.get('text')
  if not isinstance(text,str) or len(text)>20000:raise ValueError('invalid type text')
  return 'pyperclip.copy('+repr(text)+")\npyautogui.hotkey('ctrl', 'v')"
 if kind=='hotkey':
  keys=action.get('keys');keys=keys.split('+') if isinstance(keys,str) else keys
  if not isinstance(keys,list) or not 1<=len(keys)<=8 or not all(isinstance(x,str) and len(x)<=32 for x in keys):raise ValueError('invalid keys')
  keys=[{'del':'delete','esc':'escape'}.get(x.lower(),x.lower()) for x in keys]
  return 'pyautogui.hotkey('+', '.join(repr(x) for x in keys)+')'
 if kind=='scroll':
  dx,dy=action.get('dx',0),action.get('dy',0)
  if any(type(x) not in [int,float] or not math.isfinite(x) or abs(x)>100 for x in [dx,dy]):raise ValueError('invalid scroll delta')
  code=[]
  if dy:code.append('pyautogui.scroll('+str(round(dy))+')')
  if dx:code.append('pyautogui.hscroll('+str(round(dx))+')')
  return '\n'.join(code) or 'time.sleep(0)'
 if kind=='wait':
  seconds=action.get('seconds',1)
  if type(seconds) not in [int,float] or not math.isfinite(seconds) or not 0<=seconds<=60:raise ValueError('invalid wait')
  return 'time.sleep('+repr(seconds)+')' if seconds<=30 else 'time.sleep(30)\ntime.sleep('+repr(seconds-30)+')'
 raise ValueError('unsupported GUI action type')

class AFlowAgent:
 def __init__(self,bench,code,instruction,directory,task_id,phase):
  validate_candidate(code)
  self.bench,self.code,self.instruction,self.directory=bench,code,instruction,Path(directory)
  self.model=LiveModel(bench,directory,task_id,phase);self.client=self.model.meter;self.max_steps=50 if bench=='osworld_verified' else 30
  self.stopped=None;self.history=[];self.feedback='Environment initialized; no task score is available.';self.latest=None;self.events=queue.Queue();self.ack=threading.Event();self.cancel=threading.Event();self.thread=None;self.pending=None;self.outcome=None;self.answer=None;self.failure=None;self.observations=0;self.proposals=0;self.allowed_image_hashes=set();self._system_prompt='AFlow GUI broker'
 @property
 def system_prompt(self):return self._system_prompt
 @system_prompt.setter
 def system_prompt(self,value):self._system_prompt=value
 def observation(self):
  from PIL import Image
  image=self.latest['screenshot'];w,h=Image.open(io.BytesIO(image)).size
  self.observations+=1
  if self.observations>200:raise BudgetExceeded('observation request limit')
  url='data:image/png;base64,'+base64.b64encode(image).decode();self.allowed_image_hashes.add(hashlib.sha256(url.encode()).hexdigest())
  return {'screenshot':url,'width':w,'height':h,'history':copy.deepcopy(self.history),'feedback':self.feedback,'synthetic':False}
 def handler(self,method,params):
  if self.cancel.is_set():raise BudgetExceeded('episode stopped')
  if time.monotonic()-self.client.start>=7200:raise BudgetExceeded('wall-time limit reached')
  if method=='observe':return self.observation()
  if method=='llm':
   if params.get('images') and any(not isinstance(x,str) or hashlib.sha256(x.encode()).hexdigest() not in self.allowed_image_hashes for x in params['images']):raise ValueError('only actual episode screenshots may be supplied')
   try:return self.model.complete(params['role'],params['messages'],params.get('images'),params.get('response_schema'),phase=self.model.phase)
   except RunStop as e:
    self.failure=str(e)
    if fixed_module().designed_limit(str(e)):raise BudgetExceeded(str(e))
    raise RuntimeError('metered model service failed')
  if method=='finish':self.answer=params.get('answer');return {'finished':True}
  if method=='act':
   action=params['action']
   if action.get('type')=='finish':return self.handler('finish',{'answer':action.get('answer')})
   if action.get('type')=='drag' and 'to_x' in action:
    params={**params,'action':{'type':'drag','start':[action['x'],action['y']],'end':[action['to_x'],action['to_y']]}}
   self.proposals+=1
   if self.proposals>self.max_steps:raise BudgetExceeded('GUI proposal step_limit')
   obs=self.observation()
   try:code=action_code(params['action'],obs['width'],obs['height'])
   except (ValueError,TypeError,KeyError) as e:
    self.feedback='Action rejected before execution: '+str(e);return {'feedback':self.feedback,'observation':self.observation()}
   self.ack.clear();self.pending=copy.deepcopy(params['action'])
   append(self.directory/'action-intents.jsonl',{'at':time.time(),'proposal':self.proposals,'action':self.pending,'code':code})
   self.events.put(('action',code))
   while not self.ack.wait(.2):
    if self.cancel.is_set():raise BudgetExceeded('episode stopped')
   if self.cancel.is_set():raise BudgetExceeded('episode stopped')
   return {'feedback':self.feedback,'observation':self.observation()}
  raise ValueError('unknown candidate capability')
 def _run(self):
  public=self.instruction+('\n'+WEB_FINISH if self.bench=='webarena_verified' else '')
  try:
   clock=lambda:time.monotonic()-self.client.config.get('_resource_queue_seconds',0)
   self.outcome=isolated_runner(self.code,{'instruction':public},self.handler,7200,self.directory,clock)
  except BaseException as e:self.failure=self.failure or type(e).__name__+': '+str(e)[:500];self.outcome={'status':'program_error','error_kind':'environment_error','error':type(e).__name__}
  self.events.put(('finished',self.outcome))
 def predict(self,instruction,obs,**kwargs):
  self.latest=obs
  if self.pending is not None:
   self.history.append({'action':self.pending,'feedback':self.feedback});self.pending=None;self.ack.set()
  if self.thread is None:
   self.thread=threading.Thread(target=self._run,daemon=True);self.thread.start()
  while True:
   try:kind,value=self.events.get(timeout=.2)
   except queue.Empty:continue
   if kind=='action':
    (self.directory/f'screenshot-{len(self.history)+1:03d}.png').write_bytes(obs['screenshot'])
    return '',[value],{'suz_status':None}
   if self.failure:
    self.stopped=self.failure;return '',['FAIL'],{'suz_status':self.stopped,'engineering_stop':True}
   if value['status']=='finished':
    if self.bench=='osworld_verified' and isinstance(self.answer,dict) and self.answer.get('status') in ['infeasible','fail','failure']:
     self.stopped='solver_declared_fail';return '',['FAIL'],{'suz_status':self.stopped}
    self.stopped='solver_declared_done';text='FINAL_ANSWER_JSON: '+json.dumps(self.answer,ensure_ascii=False)
    return text,['DONE'],{'suz_status':self.stopped}
   if value['status'] in ['budget_stop','timeout']:
    self.stopped='step_limit: '+value.get('error','');return '',['FAIL'],{'suz_status':self.stopped}
   self.stopped='candidate_program_error';return '',['FAIL'],{'suz_status':self.stopped,'candidate_error':value}
 def record_feedback(self,status='unknown',public_message=''):self.feedback=public_message
 def close(self):
  self.cancel.set();self.ack.set()
  if self.thread:self.thread.join(timeout=15)
  self.model.close()

def own_os_environment(raw,out):
 """Use the same official VM and fixtures with a separate writable asset cache."""
 import fcntl
 os.environ['FIXED_BASELINE_CASE_DIR']=str(out);sys.path.insert(0,str(ROOT/'os_environment'))
 from cache_assets import prefetch
 from grading_cache import prepare_cache
 from environment import make_environment
 import runtime_guard
 original=runtime_guard.create_named
 def create(client,image,**kwargs):
  kwargs['labels']={**kwargs.get('labels',{}),'experiment':ROOT.name,'case':str(out),'method':'aflow'}
  return original(client,image,**kwargs)
 runtime_guard.create_named=create
 locks=ROOT/'asset-locks';locks.mkdir(exist_ok=True)
 with (locks/(raw['id']+'.lock')).open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX);prefetch(raw)
 cache=prepare_cache(ROOT/'os_environment/assets',out/'evaluation-cache',raw['id'])
 with fixed_module().cold_slot('osworld_verified'):
  env=make_environment(cache);write(out/'container.json',{'id':env.provider.container.id,'name':env.provider.container.name})
  try:obs=env.reset(task_config=raw)
  except BaseException:env.close();raise
 return env,obs

def episode(bench,row,code,out,phase):
 m=fixed_module();raw=m.task(bench,row);agent=[None]
 os.environ['FIXED_BASELINE_CASE_DIR']=str(out)
 def make(*args):
  instruction=raw['instruction'] if bench=='osworld_verified' else raw['intent']
  agent[0]=AFlowAgent(bench,code,instruction,out,row['id'],phase);return agent[0]
 m.make_agent=make;m.os_environment=own_os_environment
 m.stopped=lambda:any((ROOT/x).exists() for x in ['USER-STOP.json','MAINTENANCE-HOLD.json'])
 if bench=='osworld_verified':m.run_os(row,'aflow',out)
 else:
  sys.path[:0]=[str(FIXED),str(FIXED/'os_environment')]
  import runtime_guard
  original=runtime_guard.create_named
  def create(client,image,**kwargs):
   kwargs['labels']={**kwargs.get('labels',{}),'consumer':ROOT.name,'case':str(out),'method':'aflow'}
   return original(client,image,**kwargs)
  runtime_guard.create_named=create
  m.web_run(row,'aflow',out)
 result=read(out/'result.json')
 if agent[0] and agent[0].outcome:result['candidate_outcome']=agent[0].outcome
 if agent[0]:result['actual_tokens']=sum(x.get('usage',{}).get('prompt_tokens',0)+x.get('usage',{}).get('completion_tokens',0) for x in agent[0].client.calls.values())
 result.update(synthetic=False,code_sha256=hashlib.sha256(code.encode()).hexdigest(),phase=phase)
 write(out/'result.json',result);return result


