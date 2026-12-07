"""Paired full-native workflow replay; frozen actual prefix, zero GUI."""
from copy import deepcopy
from pathlib import Path
import json,hashlib,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'yz_source'))
from .graph import runtime_version
from .experiment import EpisodeEvaluator
from full_adapter import runtime_lock,NativeMeter
from python.main_workflow_trace import freeze_main_trace
from python.main_workflow_evaluation import main_preflight,prepare_main_input,make_agent
from python.main_workflow_execution import execute_main_workflow

def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def write(p,v):Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')

class FragmentEvaluator(EpisodeEvaluator):
    fragment=True
    def __init__(self,config,tasks,directory,client_factory,env_factory,*,stop_requested=lambda:False,**kw):
        self.config=deepcopy(config);self.directory=Path(directory);self.directory.mkdir(parents=True,exist_ok=False)
        roots=[p for p in self.directory.parents if (p/'train/registry/registry.json').is_file()]
        if len(roots)!=1:raise ValueError('fragment directory must bind exactly one existing arm registry')
        self.armroot=roots[0];self.lane_root=self.armroot.parents[1]
        if not (self.lane_root/'tasks.json').is_file() or not (self.lane_root/'cases/evolution').is_dir():
            raise ValueError('fragment lane has no task manifest or evolution cases')
        self.client_factory=client_factory;self.live=client_factory.live
        self.stop_requested=stop_requested;self.selected={};self.counter=0
    def select(self,candidate,parent):
        sources={s['task_id']:s['steps'] for r in candidate['new_experiences'] for s in r['sources']}
        root=self.lane_root
        if not (root/'cases/evolution').is_dir():raise ValueError('fragment case directory disappeared')
        for jobpath in sorted((root/'cases/evolution').glob('*/execution.json')):
            job=json.loads(jobpath.read_text());tid=job['task']['task_id']
            if tid not in sources:continue
            out=jobpath.parent/'episode';trajectory=json.loads((out/'trajectory.json').read_text())
            if not trajectory.get('completed') or trajectory.get('split')!='train':continue
            for step in sources[tid]:
                fid='F'+str(step);identity=digest({'candidate':candidate['candidate_id'],'task':tid,'frame':fid})
                frozen=self.directory/('fixture-'+identity)
                if frozen.exists():continue
                try:
                    freeze_main_trace(out,fid,frozen)
                    status=json.loads((frozen/'trace-status.json').read_text())
                    if status.get('synthetic'):raise ValueError('synthetic fragment cannot publish')
                    original=json.loads((frozen/'controller.json').read_text())['collaborationEvolution']
                    version=dict(id='native-reference',policy_id=original['version_id'],experiences=original['experiences'],workflow=original['workflow'])
                    request=self.request(tid,frozen,version,self.directory/('prefix-'+identity),'baseline')
                    Path(request['output_dir']).mkdir()
                    check=main_preflight(request,Path(request['output_dir']))
                    if not check['original_request_equivalent']:raise ValueError('original prefix diverged')
                except (ValueError,KeyError,FileNotFoundError) as error:
                    write(self.directory/('rejected-'+identity+'.json'),{'error':str(error)});continue
                record=dict(source_task_id=tid,frame_id=fid,freeze_sha256=digest(json.loads((frozen/'freeze.json').read_text())),runtime_sha256=runtime_lock())
                spec={'task_id':'fragment-'+identity,'split':'fragment'}
                self.selected[spec['task_id']]=(frozen,record)
                return [spec]
        return []
    def request(self,tid,fixture,version,out,side):
        return dict(schema_version=1,case=dict(case_id=fixture.name,task_id=tid,kind='normal',role='main_workflow',intervention_scope='main_workflow',fixture_dir=str(fixture),expect={'checks':[{'path':'state.mainWorkflowExecution.status','equals':'waiting_observation'}]}),task_level=False,arm=side,version=version,runtime_sha256=runtime_lock(),output_dir=str(out),budget_cny=8,allow_live=self.live,node='node',base_dir=str(self.directory))
    def __call__(self,spec,version):
        if self.stop_requested():raise RuntimeError('user_stop')
        frozen,record=self.selected[spec['task_id']];self.counter+=1
        out=self.directory/('pair-%05d'%self.counter);out.mkdir()
        native,_=runtime_version(version);request=self.request(record['source_task_id'],frozen,native,out,'candidate')
        write(out/'request.json',request);write(out/'input-identity.json',record)
        prepared=prepare_main_input(request,out)
        client=self.client_factory(out/'model','fragment');agent=None
        result=dict(task_id=spec['task_id'],version_id=version['version_id'],source_task_id=record['source_task_id'],input_sha256=digest(record),completed=True,engineering_error=False,score=0,cost=0,metric='production_protocol_and_executability',official_score=None,quality_gain_proven=False,actions=0,interaction_required=False)
        try:
            agent=make_agent(prepared,request,out,NativeMeter(client.meter,self.stop_requested))
            response,actions,info=execute_main_workflow(agent,agent.instruction,prepared['screenshot'])
            state=agent.bridge.call('snapshot')
            accepted=actions!=['FAIL'] and state['mainWorkflowExecution']['status'] in ('waiting_observation','terminal')
            result.update(score=int(accepted),protocol_valid=accepted,proposed_action={'actions':actions,'response':response},interaction_required=actions!=['DONE'])
            write(out/'final-controller.json',state)
        except BaseException as error:
            # No model/GUI request is retried. Protocol failures remain visible;
            # transport/accounting uncertainty stops this benchmark's new work.
            reason=str(error);protocol=type(error).__name__ in ('ValueError','TypeError','SyntaxError') or reason.startswith('main workflow')
            result.update(protocol_valid=False,error=reason,completed=protocol,engineering_error=not protocol)
            if not protocol:write(self.armroot/'ENGINEERING-HOLD.json',{'error':reason,'phase':'fragment'})
        finally:
            if agent is not None:agent.close()
            result['cost']=client.cost;result['actual_requests']=client.actual_requests
            client.close();write(out/'result.json',result)
        return result
