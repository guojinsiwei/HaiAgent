"""One real GUI wait and official grade per arm/platform; scripted models only."""
from pathlib import Path
import os,sys,json,time,importlib.util,argparse,copy,traceback
RELEASE=Path(__file__).resolve().parent;R=RELEASE.parents[1]
p=argparse.ArgumentParser();p.add_argument('arm',choices=['A','B']);p.add_argument('bench',choices=['osworld_verified','webarena_verified']);a=p.parse_args()
os.environ['ZH_PAIR_ARM_ROOT']=str(R/a.arm)
os.environ['PATH']='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin:'+os.environ['PATH']
spec=importlib.util.spec_from_file_location('paired_batch',RELEASE/'batch.py');batch=importlib.util.module_from_spec(spec);spec.loader.exec_module(batch)
base=batch.setup(a.bench);batch.verify()
sys.path.insert(0,str(base.F/'releases/v3/runtime'))
sys.path.insert(0,str(RELEASE/'source/yz_source/tests'));sys.path.insert(0,str(RELEASE))
from test_pair import GoalScript
from test_runtime import response
from python.runtime import MeteredClient

class Script(GoalScript):
    def __call__(self,payload):
        if 'stage=contract.' in payload['messages'][0]['content']:
            ctx=json.loads(payload['messages'][1]['content'][0]['text'])
            return response(json.dumps({'obligations':[dict(id='G1',quote=ctx['original_task'][:80],predicate='Retain the original public task',evidence_requirement='Inspect visible GUI',temporal_scope='final_state')]}))
        result=super().__call__(payload)
        if self.calls and self.calls[-1]['role']=='solver':
            return response('## Thought:\nSynthetic integration diagnostic; inspect by scrolling\n## Action:\nScroll\n```python\npyautogui.scroll(-1,x=100,y=100)\n```')
        return result

class FakeClient:
    failure=None
    def __init__(self,directory,variant,phase):
        directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
        cfg=base.fixed().model_config(a.bench,'zero-model-diagnostic','diagnostic',directory)
        cfg.update(allow_live=False,input_cny_per_million=0,output_cny_per_million=0)
        cfg.pop('shared_budget',None)
        for key in ('provider_hold_file','transport_gate_directory','provider_key_file'):cfg.pop(key,None)
        base.write(directory/'model-config.json',cfg)
        self.meter=MeteredClient(cfg,directory,sender=Script())
    def close(self):pass
base.Client=FakeClient
key=R.name+':v2-scroll-diagnostic:'+a.arm+':'+a.bench
out=RELEASE/'preflight'/a.arm/a.bench;out.mkdir(parents=True,exist_ok=False)
base.write(out/'identity.json',{'synthetic_model':True,'paid_requests':0,'training':False,'gui_limit':1})
started=time.monotonic()
while batch.pool.request(a.bench,'without_memory',key) is None:
    if time.monotonic()-started>3600:raise RuntimeError('bounded preflight capacity wait')
    time.sleep(2)
batch.pool.bind(a.bench,key,os.getpid())
try:
    tasks=base.read(batch.R/'tasks.json');task=next(t for t in tasks if t['split']=='train' and not batch.dependency(t))
    row=next(x for x in base.read(batch.R/'plan.json')['rows'] if x['id']==task['task_id'])
    cfg=base.read(batch.R/'configs/without_memory.json');version=base.read(batch.R/'initial-version.json')
    native=base.Adapter;holder=[]
    class Diagnostic(native):
        def predict(self,instruction,obs):
            if self.dispatched:
                self.stopped='diagnostic_gui_limit'
                return '',['DONE'],{'suz_status':self.stopped,'external_limit':True}
            return super().predict(instruction,obs)
    def make(*args):
        agent=Diagnostic('without_memory',task['instruction'],out,task['task_id'],cfg,version);holder.append(agent);return agent
    m=base.fixed();m.make_agent=make
    if a.bench=='osworld_verified':
        m.os_environment=lambda raw,directory:base.environment(raw,directory,holder);m.run_os(row,'zh-zero-model-diagnostic',out)
    else:m.web_run(row,'zh-zero-model-diagnostic',out)
    result=base.read(out/'result.json')
    passed=result.get('status')=='completed' and isinstance(result.get('official_score'),(int,float)) and result.get('gui_actions')==1
    replay=None
    if passed:
        from python.main_workflow_trace import freeze_main_trace
        from python.main_workflow_evaluation import main_preflight
        from additive.graph import runtime_version
        from full_adapter import runtime_lock
        fixture=out/'frozen';freeze_main_trace(out,'F0',fixture)
        replaydir=out/'replay';replaydir.mkdir()
        native_version,_=runtime_version(version)
        request=dict(schema_version=1,case=dict(case_id='diagnostic',task_id=task['task_id'],kind='normal',role='main_workflow',intervention_scope='main_workflow',fixture_dir=str(fixture),expect={'checks':[{'path':'state.mainWorkflowExecution.status','equals':'waiting_observation'}]}),task_level=False,arm='baseline',version=native_version,runtime_sha256=runtime_lock(),output_dir=str(replaydir),budget_cny=8,allow_live=False,node='node',base_dir=str(out))
        replay=main_preflight(request,replaydir)
        passed=passed and replay['original_request_equivalent'] and replay['model_calls']==0
    base.write(out/'VERIFY.json',{'passed':passed,'native_prefix_replay':replay,'paid_requests':0,'synthetic_requests':result.get('model_requests'),
        'actual_gui_actions':result.get('gui_actions'),'official_score':result.get('official_score'),'training':False,'result':result})
finally:batch.pool.release(a.bench,key)
