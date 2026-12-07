import sys,json,time
from pathlib import Path
from pilot import R,read,write,load_variant
v=sys.argv[1];load_variant(v)
from additive.evolution import Registry,LearningFunction
cfg=read(R/'agent-config.json');reg=Registry(R/'learning'/v/'capture-registry',cfg)
class NoCalls:
 live=True;model='glm-5.3-flash';reasoning_effort='low'
 def complete(self,*args):raise AssertionError('Validation must not call a model')
learner=LearningFunction(cfg,reg,NoCalls());histories={x['task_id']:x for x in read(R/'learning-trajectories.json')};rows={}
for lane in ['task','workflow']:
 d=R/'learning'/v/('learn_'+lane);p=d/'proposal.json'
 if not p.exists():continue
 response=read(p)['response']
 try:
  result=learner._propose(lane,read(R/'version.json'),histories,response,exposed_task_ids=list(histories));rows[lane]={'valid':True,'native_validation':result,'decision':response.get('decision'),'published':False}
 except Exception as e:rows[lane]={'valid':False,'error':type(e).__name__+': '+str(e),'decision':response.get('decision'),'published':False}
 assert reg.current()['version_id']==read(R/'version.json')['version_id']
 write(d/'validation.json',rows[lane])
write(R/'learning'/v/'VALIDATION.json',{'at':time.time(),'lanes':rows,'active_version_unchanged':True,'real_model_calls':0,'published':False})
print(v,json.dumps(rows))
