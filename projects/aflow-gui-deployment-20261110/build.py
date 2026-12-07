from pathlib import Path
import json
D=Path(__file__).resolve().parent
A=D.parent/'adas-gui-deployment-20261109'
s=json.loads((D/'source.json').read_text(encoding='utf-8-sig'))
for n,v in s.items():
 p=D/'peer-source'/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(v,encoding='utf-8')
t=(A/'live_runtime.py').read_text(encoding='utf-8')
t=t.replace('ADAS','AFlow').replace('adas','aflow').replace('20261109','20261110')
t=t.replace('from common.budget import BudgetExceeded','from common.budget import BudgetStop as BudgetExceeded')
t=t.replace('from common.isolation import validate_candidate','from common.isolation import validate_source\ndef validate_candidate(code):\n packet=json.loads(code);validate_source(packet["graph"],packet["prompt"])')
t=t.replace("worker=SOURCE/'common/worker.py'","worker=ROOT/'runtime-worker.py'")
t=t.replace('Only when an action is requested return {"thinking":"brief evidence","action":{...}}.', 'When an action is requested return the action object directly, for example {"type":"click","x":100,"y":100}; do not wrap it in an action field.')
start=t.index('def isolated_runner(');end=t.index('\ndef action_code',start)
t=t[:start]+'''def isolated_runner(code,task,handler,timeout,directory,clock):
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
 def send(value):box.stdin.write(json.dumps(value)+'\\n');box.stdin.flush()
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
    if request['method']=='finish':finished=True
    send({'ok':True,'result':result})
   except BudgetExceeded as e:return {'status':'budget_stop','error':str(e)}
   except (ValueError,PermissionError) as e:send({'ok':False,'error':type(e).__name__,'detail':str(e)})
  return {'status':'timeout','error':'effective execution limit'}
 finally:
  done.set();box.kill();box.wait(timeout=5);thread.join(timeout=2)
  box.stdin.close();box.stdout.close()
''' +t[end:]
# Original AFlow action spelling is preserved at the capability boundary.
t=t.replace("if method=='act':\n   self.proposals", "if method=='act':\n   action=params['action']\n   if action.get('type')=='finish':return self.handler('finish',{'answer':action.get('answer')})\n   if action.get('type')=='drag' and 'to_x' in action:\n    params={**params,'action':{'type':'drag','start':[action['x'],action['y']],'end':[action['to_x'],action['to_y']]}}\n   self.proposals")
t=t.replace('   return self.observation()\n  raise ValueError', "   return {'feedback':self.feedback,'observation':self.observation()}\n  raise ValueError")
t=t.replace("phase=self.model.phase)\n   except RunStop", "phase=self.model.phase)\n   except RunStop")
(D/'live_runtime.py').write_text(t,encoding='utf-8')
w=s['common/worker.py']
start=w.index('    graph_path, prompt_path =');end=w.index('    operators =',start)
w=w[:start]+w[end:]
start=w.index('    if len(sys.argv) == 4');end=w.index('    asyncio.run',start)
w=w[:start]+'''    for name in ('prompt','graph'):
        module = types.ModuleType(name)
        sys.modules[name] = module
        exec(compile(initial[name], '<candidate-'+name+'>', 'exec'), module.__dict__)
    graph = sys.modules['graph']
'''+w[end:]
(D/'runtime-worker.py').write_text(w,encoding='utf-8')
main=(A/'adas_live.py').read_text(encoding='utf-8').replace('ADAS','AFlow').replace('adas','aflow')
main=main.replace('from adapters.aflow_gui.search import MetaAgentSearch','from adapters.aflow_gui.search import parse_proposal,write_candidate,GUI_CONTRACT\nfrom adapters.aflow_gui.upstream import utilities\nfrom adapters.aflow_gui.fixtures import graph,PROMPT\nfrom common.isolation import validate_source\nimport numpy as np,random,statistics')
start=main.index('def run_benchmark(');end=main.index('\ndef main(',start)
main=main[:start]+'''def run_benchmark(bench):
 run=ROOT/'runs'/bench;run.mkdir(parents=True,exist_ok=True)
 lock=(run/'optimizer.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 assert not (run/'launch.json').exists(),'Existing run preserved; no automatic replay'
 write(run/'launch.json',{'at':time.time(),'pid':os.getpid(),'initial_designs':1,'new_candidates':20,'repeats':3,'selection':'last_valid_evaluated_candidate'})
 model=LiveModel(bench,run/'meta','meta','optimization',meta=True)
 np.random.seed(42);random.seed(42)
 try:
  DataUtils,ExperienceUtils,ConvergenceUtils,GraphUtils=utilities()
  du,eu,cu,gu=DataUtils(str(run)),ExperienceUtils(str(run)),ConvergenceUtils(str(run)),GraphUtils(str(run))
  workflows=run/'workflows';workflows.mkdir();scores=[];eligible=[];evaluator=Evaluator(bench,run)
  tasks=read(FIXED/'splits'/bench/'manifest.json')['tasks'];forbidden=[x['id'] for x in tasks if x['split']=='evolution']
  initial=graph(50 if bench=='osworld_verified' else 30)
  initial=initial.replace('"history": observation["history"]','"history": observation["history"], "width":observation["width"], "height":observation["height"], "feedback":observation.get("feedback", "")')
  write_candidate(workflows/'round_1',initial,PROMPT,round=1,parent_id=None,modification='W0 initialization',status='proposed')
  def evaluate_round(r):
   d=workflows/f'round_{r}';code=json.dumps({'graph':(d/'graph.py').read_text(),'prompt':(d/'prompt.py').read_text()},sort_keys=True)
   validate_source(json.loads(code)['graph'],json.loads(code)['prompt'],forbidden)
   rows=evaluator(code,f'round_{r}')
   for repeat in range(3):
    part=[x for x in rows if x['repeat']==repeat];cost=sum(x['cost_cny'] for x in part)
    scores.append({'round':r,'score':statistics.mean(x['score'] for x in part),'avg_cost':cost/len(part),'total_cost':cost,'currency':'CNY'})
   du.save_results(str(workflows/'results.json'),scores)
   valid=all(x['status']=='completed' for x in rows);score=statistics.mean(x['score'] for x in rows)
   meta=read(d/'candidate.json');meta.update(status='evaluated',eligible=valid,score=score);write(d/'candidate.json',meta)
   write(d/'log.json',[{'status':x['status'],'error':x.get('error')} for x in rows])
   if valid:eligible.append(r)
   return score
  evaluate_round(1)
  assert eligible,'W0 program error; inspect before continuing'
  for r in range(2,22):
   if stop():raise EvaluationInterrupted('User stop')
   d=workflows/f'round_{r}';d.mkdir();proposal=None;rejection=''
   for attempt in range(3):
    pool=[x for x in du.get_top_rounds(4) if x['round'] in eligible];assert pool
    parent=du.select_round(pool)
    pp,pg=gu.read_graph_files(parent['round'],str(workflows));experience=eu.load_experience()
    prompt=gu.create_graph_optimize_prompt(eu.format_experience(experience,parent['round']),parent['score'],pg,pp,'Custom(ctx,role), Review(ctx), Ensemble(ctx): model-only operators; ctx.act: GUI action','visual GUI',du.load_log(parent['round']))
    prompt+=GUI_CONTRACT+'\\nUse actual observation.width/height, native screenshot pixels. Scroll is wheel ticks, positive dy UP. At most 50 OS or 30 Web raw GUI calls. Previous rejection: '+rejection
    raw=json.dumps(model.complete('optimizer',[{'role':'user','content':prompt}],response_schema={'required':['modification','graph','prompt']},phase='optimization'))
    (d/f'raw_attempt_{attempt}.txt').write_text(raw)
    try:
     p=parse_proposal(raw);validate_source(p['graph'],p['prompt'],forbidden)
     if p['graph']==pg and p['prompt']==pp:raise ValueError('Unchanged candidate')
     if not eu.check_modification(experience,p['modification'],parent['round']):raise ValueError('Repeated modification')
     proposal=p;break
    except (ValueError,SyntaxError) as e:rejection=str(e);write(d/f'rejection_{attempt}.json',{'reason':rejection})
   if proposal is None:write(d/'candidate.json',{'round':r,'status':'rejected','reason':rejection});continue
   write_candidate(d,proposal['graph'],proposal['prompt'],round=r,parent_id=parent['round'],modification=proposal['modification'],status='proposed')
   score=evaluate_round(r);record=eu.create_experience_data(parent,proposal['modification']);eu.update_experience(str(d),record,score)
   converged,first,last=cu.check_convergence(top_k=3)
   write(d/'convergence.json',{'observed':bool(converged),'early_stop_enabled':False,'reason':'fixed common twenty-candidate budget'})
  final=eligible[-1];d=workflows/f'round_{final}';frozen=run/'frozen';frozen.mkdir()
  code=json.dumps({'graph':(d/'graph.py').read_text(),'prompt':(d/'prompt.py').read_text()},sort_keys=True);(frozen/'code.py').write_text(code)
  write(frozen/'manifest.json',{'at':time.time(),'round':final,'code_sha256':digest(frozen/'code.py'),'selection':'last_valid_evaluated_candidate','test_feedback_used':False})
  rows=evaluator(code,f'round_{final}',split='test')
  write(run/'completion.json',{'at':time.time(),'test_tasks':len(rows),'successes':sum(x['score']==1 for x in rows),'final_round':final})
 except BaseException as e:
  write(run/'status.json',{'at':time.time(),'stage':'blocked','error':type(e).__name__+': '+str(e)[:1000],'automatic_replay':False})
  write(run/'failure.json',{'traceback':traceback.format_exc()})
 finally:model.close()
''' +main[end:]
(D/'aflow_live.py').write_text(main,encoding='utf-8')
prep=(A/'prepare_live.py').read_text(encoding='utf-8').replace('ADAS','AFlow').replace('adas','aflow').replace('20261109','20261110')
prep=prep.replace("SOURCE=Path('/data/share/lizh639/aflow-gui-reproduction-20261110')","SOURCE=Path('/home/lizh639/aflow_gui_reproduction_20261109_232919_ec8788')")
prep=prep.replace("FIXED=Path('/data/share/lizh639/frozen-baselines-20261110')","FIXED=Path('/data/share/lizh639/frozen-baselines-20261109')")
prep=prep.replace(",'pyproject.toml'",'').replace('2702bee8fefda42255efc5be9f60e3bd3db96ae4','3f457218fc716093fe53f6df8a5d5e6379d66346').replace("'initial_architectures':7","'initial_architectures':1").replace("'initial_designs':7","'initial_designs':1")
prep=prep.replace("'AFlow':'not implemented in supplied project'","'live_adapter_separate':True")
prep+= "\n(ROOT/'source/upstream').symlink_to(SOURCE/'upstream',target_is_directory=True)\n"
(D/'prepare_live.py').write_text(prep,encoding='utf-8')
pre=(A/'preflight_live.py').read_text(encoding='utf-8')
start=pre.index('CODE=');end=pre.index('\ndef main',start)
pre=pre[:start]+'''import json
CODE=json.dumps({'graph':"class Workflow:\\n async def run(self,task,ctx):\\n  await ctx.observe()\\n  await ctx.act({'type':'hotkey','keys':['esc']})\\n  await ctx.finish()\\n",'prompt':'INSTRUCTION="zero-model diagnostic"'})
'''+pre[end:]
(D/'preflight_live.py').write_text(pre,encoding='utf-8')
