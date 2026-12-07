"""Common production host; initial Graph is the only A/B algorithm difference."""
from pathlib import Path
import copy,json,sys,subprocess,hashlib
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'yz_source'))
from additive.graph import runtime_version

_LOCK=None
def runtime_lock():
    global _LOCK
    if _LOCK is None:
        _LOCK=json.loads(subprocess.check_output(['node',str(ROOT/'cli.mjs'),'lock'],text=True,encoding='utf-8'))['sha256']
    return _LOCK

def native_config(config,version,transport,taskid,benchmark):
    _,collaboration=runtime_version(version)
    cfg=copy.deepcopy(transport)
    cfg.update(mode='suz',task_id=taskid,solver_model=config['model'],role_model=config['model'],
        role_reasoning_effort='low',solver_reasoning_effort='low',output_recovery_reasoning_effort='low',
        structured_context=True,adaptive_recovery=True,active_verification=True,planner_contract=True,
        hld_critic=True,critic_backend='hld',hld_controls=True,goal_policy_v061=True,reliable_evidence=True,
        route_execution=False,route_feedback=True,task_memory_enabled=True,semantic_completion_audit=True,
        collaboration_evolution=collaboration,collaboration_source_sha256=runtime_lock(),
        collaboration_learning={'enabled':False},external_vlm_adapter=True,
        require_final_answer=benchmark=='webarena_verified',coordinate_type='qwen25',platform='ubuntu',
        history_type='action_history',gui_sync={'enabled':False},**config['limits'])
    cfg.setdefault('max_output_tokens',8192);cfg.setdefault('role_max_tokens',8192)
    cfg.setdefault('controller_startup_timeout',180);cfg.setdefault('controller_rpc_timeout',180)
    return cfg

class NativeMeter:
    """Translate transport stop identity without retrying any paid request."""
    def __init__(self,meter,stop):self.meter=meter;self.stop=stop;self.testing=getattr(meter,'testing',False)
    def complete(self,role,payload):
        from python.runtime import RunStop
        if self.stop():raise RunStop('User stop at model boundary')
        try:return self.meter.complete(role,payload)
        except BaseException as exc:
            if type(exc).__name__ in ('RunStop','TransientTransport','EmptyOutput'):raise RunStop(str(exc)) from exc
            raise

def install(base,benchmark):
    class Adapter:
        def __init__(self,variant,instruction,out,taskid,config,version):
            from python.suz_agent import SUZAgent
            self.service=base.Client(out,variant,'solve');self.client=self.service.meter
            self.config=config;self.version=copy.deepcopy(version);self.out=Path(out)
            self.instruction=instruction;self.taskid=taskid;self.pending=None;self.receipt_image=None
            self.dispatched=0;self.feedback='Execution receipt; inspect screenshot';self.stopped=None
            cfg=native_config(config,version,base.read(self.out/'model-config.json'),taskid,benchmark)
            self.native=SUZAgent(cfg,self.out,client=NativeMeter(self.client,base.stopped))
            self.max_steps=config['limits']['max_steps'];self.system_prompt=self.native.system_prompt
            base.write(self.out/'run-config.json',cfg)
        @property
        def system_prompt(self):return self.native.system_prompt
        @system_prompt.setter
        def system_prompt(self,value):self.native.system_prompt=value
        def after_step(self,after):
            self.receipt_image=after
            (self.out/f'dispatch-receipt-{self.dispatched:03d}.png').write_bytes(after)
        def predict(self,instruction,obs):
            if base.stopped():self.stopped='user_stop';raise RuntimeError('user_stop')
            self.pending=None;self.receipt_image=None
            result=self.native.predict(instruction,obs)
            response,actions,info=result
            self.stopped=self.native.stopped
            if actions==['FAIL']:
                reason=self.stopped or 'forbidden_voluntary_abandonment'
                base.write(self.out/'non_model_stop.json',{'reason':reason,'submitted_fail':False})
                # External limits submit current state for grading without a FAIL action.
                # Only recognized external resource limits are valid graded ends.
                if (any(x in reason.lower() for x in ('request limit','wall-time','time limit','budget limit','prediction limit')) and 'main workflow' not in reason) or reason in ('main workflow aborted: main workflow: solver call limit','main workflow aborted: main workflow: role call limit','main workflow aborted: main workflow: step limit','main workflow model request limit reached'):
                    self.stopped='external_resource_limit: '+reason
                    return response,['DONE'],{**info,'suz_status':self.stopped,'external_limit':True}
                raise RuntimeError('native_protocol_or_engineering_stop: '+reason)
            if actions!=['DONE']:
                self.pending=True;self.dispatched+=1
            return response,actions,info
        def record_feedback(self,status='unknown',public_message=''):
            self.feedback=public_message;self.native.record_feedback(status,public_message)
            if benchmark=='webarena_verified' and self.pending and public_message=='Fresh screenshot returned; task success unverified':
                p=self.out/'last-observation.png'
                if p.exists():self.receipt_image=p.read_bytes()
        def close(self):
            try:
                if self.native.bridge:
                    state=self.native.bridge.call('snapshot')
                    if state.get('pendingAction') and self.receipt_image and not state.get('halted'):
                        import base64
                        self.native.bridge.call('observe',value={'base64':base64.b64encode(self.receipt_image).decode(),
                            'metrics':None,'keyframes':[],'receipt':self.native.feedback or {'status':'unknown','publicMessage':self.feedback}})
                    self.native.finish_task('agent_sentinel' if self.stopped else 'step_limit')
                    state=self.native.bridge.call('snapshot')
                    events=[json.loads(x) for x in (self.out/'agent.jsonl').read_text().splitlines() if x.strip()]
                    transitions=[dict(step=i,**t) for i,t in enumerate(state.get('transitions',[]))]
                    base.write(self.out/'trajectory.json',dict(task_id=self.taskid,instruction=self.instruction,split='train',
                        completed=False,version_id=self.version['version_id'],transitions=transitions,events=events,
                        native_state=state,native_run_dir=str(self.out),source_runtime_sha256=runtime_lock(),
                        task_experiences=[],features=self.config['features']))
            except BaseException as error:
                base.write(self.out/'adapter-close-error.json',{'error':type(error).__name__+': '+str(error)})
            finally:
                try:self.native.close()
                except BaseException as error:base.write(self.out/'adapter-close-error.json',{'error':type(error).__name__+': '+str(error)})
                finally:self.service.close()
    base.Adapter=Adapter
