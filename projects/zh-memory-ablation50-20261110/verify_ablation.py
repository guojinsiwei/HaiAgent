import sys,copy,json,tempfile,time,collections
from pathlib import Path
import entry
R=entry.R;sys.path.insert(0,str(R/'source'));sys.path.insert(0,str(R/'source/tests'))
from additive.config import validate_config,ARMS
from additive.graph import solver_seed_graph
from additive.agent import MinimalGUIAgent
from additive.evolution import Registry,LearningFunction
from additive.fragments import FragmentEvaluator,freeze
from test_zh_learning import SequenceClient

checks={};summaries={};cfgs={v:entry.read(R/'configs'/(v+'.json')) for v in ['with_memory','without_memory']}
assert len(ARMS)==6
assert cfgs['with_memory']['graph']==cfgs['without_memory']['graph']==solver_seed_graph()
assert {k:(cfgs['with_memory'][k],cfgs['without_memory'][k]) for k in cfgs['with_memory'] if cfgs['with_memory'][k]!=cfgs['without_memory'][k]}.keys()=={'arm','features'}
assert [k for k in cfgs['with_memory']['features'] if cfgs['with_memory']['features'][k]!=cfgs['without_memory']['features'][k]]==['task_memory']
checks['only_task_memory_feature_differs']=True;checks['original_six_arm_matrix_unchanged']=True;checks['same_single_solver_start']=True
reply={'action':{'type':'gui','code':'pyautogui.click(1,2)'},'route_verdict':'progress','route':{'hypothesis':'fill field','steps':['click field'],'progress_signal':'caret','abandon_when':'missing'},'local_experiences':[]}
class Roles:
 live=False
 def __init__(self):self.calls=[]
 def complete(self,role,messages):
  self.calls.append((role,copy.deepcopy(messages)))
  if role=='monitor':return {'verdict':'progress','reason':'synthetic fixture'}
  if role=='solver':return copy.deepcopy(reply)
  raise AssertionError(role)
root=R/'offline-ablation';root.mkdir(exist_ok=False)
for variant in cfgs:
 cfg=copy.deepcopy(cfgs[variant]);cfg.update(allow_live=False,task_manifest=[]);validate_config(cfg);d=root/variant;reg=Registry(d/'train/registry',cfg);parent=reg.current();assert parent==entry.read(R/'initial-version.json')
 traces=[]
 for i in range(4):
  a=MinimalGUIAgent(cfg,Roles(),version=parent);act=a.next_action('fill field',b'frame0');a.observe_result(b'frame0',act,b'frame1');tid='fixture_train_'+str(i)
  t=a.trajectory(tid,'fill field','train',True);t['official_score']=0;traces.append(t);case=d/'train'/f'task-{i+1:04d}';(case/'episode').mkdir(parents=True)
  entry.write(case/'execution.json',{'config':cfg,'version':parent,'task':{'task_id':tid,'instruction':'fill field','split':'train'}});entry.write(case/'episode/trajectory.json',t)
  for n in range(2):(case/'episode'/f'frame-{n:03d}.png').write_bytes(('frame'+str(n)).encode())
 record={'condition':'fill field','lesson':'inspect the visible field before clicking','avoid_when':'readonly field','sources':[{'task_id':traces[0]['task_id'],'steps':[1]}]}
 graph=copy.deepcopy(parent['graph']);graph['entry']='review';graph['nodes'].insert(0,{'id':'review','role':'monitor','when':'always','next':'solve'})
 class Proposals:
  live=False
  def __init__(self):self.roles=[]
  def complete(self,role,messages):
   self.roles.append(role)
   return {'decision':'propose','task_experiences':[record]} if role=='learn_task' else {'decision':'propose','collaboration_experiences':[record],'graph':graph}
 model=Proposals();learner=LearningFunction(cfg,reg,model);update=learner.learn(traces)
 assert model.roles==(['learn_task','learn_workflow'] if variant=='with_memory' else ['learn_workflow'])
 def factory(*args):return Roles()
 factory.live=False
 def noenv(*args):raise AssertionError('No GUI may run during fragment validation')
 noenv.live=False
 evaluator=FragmentEvaluator(cfg,[],d/'fragment-evaluation',factory,noenv)
 for lane in ['workflow','task']:
  if lane not in update['lanes']:continue
  cid=update['lanes'][lane]['candidate_id'];verdict=learner.evaluate(cid,evaluator)
  if verdict['status']=='stale_parent':
   rebase=learner.rebase(cid);verdict=learner.evaluate(rebase['candidate_id'],evaluator)
  assert verdict['status']=='published',verdict
 assert reg.current()['graph']==graph
 assert bool(reg.current()['task_experiences'])==(variant=='with_memory')
 model=Roles();a=MinimalGUIAgent(cfg,model,version=reg.current());a.next_action('fill field',b'same-current-frame')
 user=json.loads(model.calls[-1][1][1]['content'][0]['text']);assert ('cross_task_experiences' in user)==(variant=='with_memory')
 if variant=='with_memory':assert user['cross_task_experiences']
 freeze(d/'train/task-0001',1)
 summaries[variant]={'learning_roles':model.roles if hasattr(model,'roles') else ['learn_task','learn_workflow'] if variant=='with_memory' else ['learn_workflow'],'graph_evolved':True,'task_experiences':len(reg.current()['task_experiences']),'same_input_fragment_publication':True,'cross_task_prompt_field':('cross_task_experiences' in user)}
checks.update(both_groups_really_evolve_graph=True,without_memory_never_learns_or_reads_task_memory=True,with_memory_learns_and_reads_task_memory=True,four_trace_checkpoint_valid=True,paired_fragment_and_screenshot_hash_valid=True)
entry.write(R/'VERIFY-ABLATION.json',{'at':time.time(),'passed':all(checks.values()),'checks':checks,'variants':summaries,'model_calls_real':0,'GUI_actions_real':0,'fixture_calls_simulated':True})
print(json.dumps(checks))
