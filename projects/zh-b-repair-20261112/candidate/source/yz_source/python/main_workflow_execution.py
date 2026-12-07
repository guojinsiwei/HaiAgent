"""Host for the complete, version-pinned Agent workflow.

Only single native operations live here. The graph owns their ordering and all
role handoffs. GUI execution stays in run_osworld, after this host yields.
"""
from __future__ import annotations
import copy
import sys

from .runtime import RunStop
from .actions import validate_actions, click_points, has_inspection_action, is_observation_only
from .answer_artifact import proposed_answer, answer_protocol_hint
from .gui_controls import ControlYield
from .goal_policy import answer_contract, validate_deliverable, FAILURE_REVIEW, validate_failure_review
from .main_workflow_trace import MainWorkflowTrace


def main_workflow_config(config):
    collaboration=config.get('collaboration_evolution') or {}
    workflow=collaboration.get('workflow') or {}
    return workflow if workflow.get('hook')=='agent_main' else None


def validate_main_host_config(config):
    if not main_workflow_config(config):return
    if config.get('mode','suz')!='suz':raise ValueError('main workflow requires SUZ mode')
    if not all(config.get(key) for key in ('structured_context','adaptive_recovery','active_verification')):
        raise ValueError('main workflow requires structured_context, adaptive_recovery and active_verification')
    # External Critic is an atomic adapter with its own validated request meter.
    # Existing Agent construction verifies the required external-backend flags.


class _BoundedClient:
    def __init__(self, agent, client, frame, limit, trace=None):
        self.agent,self.client,self.frame,self.limit=agent,client,frame,limit
        self.trace=trace
        counts=getattr(agent,'_main_model_counts',{})
        agent._main_model_counts=counts
        self.counts=counts
        self.native_attempt=getattr(client,'_complete_once',None)
        self.had_instance_attempt='_complete_once' in getattr(client,'__dict__',{})
        self.instance_attempt=getattr(client,'__dict__',{}).get('_complete_once')
        if callable(self.native_attempt):client._complete_once=self._attempt
    def __getattr__(self,name):return getattr(self.client,name)
    def _admit(self,role):
        count=self.counts.get(self.frame,0)
        if count>=self.limit:raise RunStop('main workflow model request limit reached')
        self.counts[self.frame]=count+1
        self.agent._audit('main_workflow_model_call',{'frame_id':self.frame,'role':role,'ordinal':count+1,'limit':self.limit})
    def _attempt(self,role,payload,*args,**kwargs):
        self._admit(role)
        return self.native_attempt(role,payload,*args,**kwargs)
    def complete(self,role,payload,*args,**kwargs):
        request=self.trace.request(role,payload) if self.trace is not None else None
        try:
            if not callable(self.native_attempt):self._admit(role)
            output=self.client.complete(role,payload,*args,**kwargs)
        except BaseException as error:
            if self.trace is not None:self.trace.failed(request,error)
            raise
        if self.trace is not None:self.trace.returned(request,output)
        return output
    def close(self):
        if callable(self.native_attempt):
            if self.had_instance_attempt:self.client._complete_once=self.instance_attempt
            else:del self.client._complete_once


def _solver(agent,instruction,screenshot,kwargs):
    agent.guidance=agent.bridge.call('context',role='solver')
    if agent.goal_policy_v061:agent.guidance['payload']['public_answer_contract']=answer_contract(instruction)
    lengths=tuple(len(value) for value in (agent.actions,agent.observations,agent.cots))
    try:
        response,actions,info=agent._main_solver_once(instruction,screenshot,**kwargs)
        validate_actions(actions)
        if actions==['FAIL']:raise ValueError('Voluntary abandonment is forbidden; continue with a GUI action or evidence-based recovery')
        proposal={'response':response,'actions':actions,'info':info,'lengths':lengths,'rolled_back':False,
                  'frame_id':agent.guidance['payload'].get('frame_id')}
        if actions in (['DONE'],['FAIL']):
            agent._rollback_proposal(lengths);proposal['rolled_back']=True
        return ('done' if actions==['DONE'] else 'fail' if actions==['FAIL'] else 'action'),proposal
    except ControlYield as event:
        agent._rollback_proposal(lengths)
        if event.request is not None:
            try:agent.bridge.call('control',value=event.request)
            except (ValueError,TypeError,KeyError) as exc:
                agent.bridge.call('control',value={'action':'reject','reason':str(exc),'kind':'metadata','proposal':event.request})
        elif not event.recorded:
            agent.bridge.call('control',value={'action':'reject','reason':event.reason,'kind':'solver_protocol'})
        agent._audit('main_workflow_solver_control',{'reason':event.reason,'executed':False})
        return 'error',None
    except RunStop:
        agent._rollback_proposal(lengths)
        raise
    except (ValueError,TypeError,SyntaxError) as exc:
        agent._rollback_proposal(lengths)
        agent._recover('solver_protocol',str(exc))
        return 'error',None


def _capture_completion(agent,proposal,instruction):
    if not proposal or proposal['actions']!=['DONE']:return False
    response,info=proposal['response'],proposal['info']
    try:
        if agent.config.get('reliable_evidence'):
            answer=proposed_answer(response)
            if agent.config.get('require_final_answer'):
                if answer is None:raise ValueError('Completion requires FINAL_ANSWER_JSON SUCCESS deliverable')
                from additive.web_answer import validate_answer
                validate_answer(__import__('json').dumps(__import__('json').JSONDecoder().raw_decode(response.rsplit('FINAL_ANSWER_JSON:',1)[1].lstrip())[0]))
            if agent.goal_policy_v061:validate_deliverable(answer,instruction)
            agent.bridge.call('proposed_answer',value=answer)
            if agent.config.get('require_final_answer') and (answer is None or answer.get('status')!='SUCCESS'):
                raise ValueError('Completion requires a valid FINAL_ANSWER_JSON SUCCESS deliverable')
        current=agent.bridge.call('context',role='solver')
        if current['payload'].get('critic_control',{}).get('blocked'):
            raise ValueError('Unchanged completion review is blocked; inspect the unresolved fact')
        agent.completion_proposal=(response,copy.deepcopy(info))
        # Recording a new Solver claim does not reset the verification plan.
        # It gives the controller a current-frame native provenance event.
        agent.bridge.call('completion_candidate',value=str(info.get('thought',response)))
        _completion_record(agent,'completion-candidate.json',{'response':response,'info':info,
            'frame_id':current['payload'].get('frame_id'),'verified':False,'submitted':False})
        return True
    except (ValueError,TypeError,KeyError) as exc:
        agent._recover('solver_protocol',str(exc)+' '+answer_protocol_hint())
        return False


def _review_contract(agent):
    try:
        state=agent.bridge.call('snapshot');draft=state.get('pendingContract')
        if not draft or draft['frame']!=state['current']:raise ValueError('current Graph contract draft required')
        context=agent.bridge.call('context',role='planner',stage='contract')
        value=agent._review_public_contract(draft['value'],context,context['images'])
        agent.bridge.call('apply',role='planner',stage='contract',value=value)
        return True
    except (ValueError,TypeError,KeyError) as error:
        agent._recover('contract',str(error));return False


def _failure_review(agent,proposal):
    return False  # Model-initiated failure is prohibited for every graph.
    if not proposal or proposal['actions']!=['FAIL']:return False
    if not agent.goal_policy_v061:return True
    context=agent.bridge.call('context',role='critic',stage='audit')
    frame=context['payload']['frame_id']
    reviews=getattr(agent,'failure_reviews',{});agent.failure_reviews=reviews
    review=reviews.get(frame)
    if review is None:
        data={'original_task':agent.instruction,'frame_id':frame,
              'evidence':context['payload'].get('evidence',{}),'visual':context['payload'].get('visual',{}),
              'untrusted_solver_failure':str(proposal['info'].get('thought',proposal['response']))[-6000:]}
        try:
            review=agent._policy_review('failure_review',FAILURE_REVIEW,data,context['images'],
                lambda value:validate_failure_review(value,frame,set(data['evidence'])))
        except (ValueError,TypeError,KeyError) as exc:
            agent._recover('solver_failure','FAIL review unavailable: '+str(exc));return False
        reviews[frame]=review
    agent.bridge.call('failure_review',value=review)
    if review['decision']=='fail':return True
    agent._recover('solver_failure',review['reason']+' Next: '+review['next_step'])
    return False


def _dispatch(agent,proposal):
    if not proposal or proposal['actions'] in (['DONE'],['FAIL']):return False
    try:
        actions,info=proposal['actions'],proposal['info']
        gate=agent.bridge.call('propose',value={'actions':actions,'description':info.get('action',str(actions)),
            'points':click_points(actions,agent.screen_size),'inspectionAction':has_inspection_action(actions),
            'readOnly':is_observation_only(actions)})
        if not gate.get('allowed'):raise ValueError(gate.get('reason','Action rejected before dispatch'))
        proposal['dispatched']=True
        if proposal.get('frame_id') is not None:
            history=getattr(agent,'_main_history_frames',[])
            history.append(proposal['frame_id']);agent._main_history_frames=history
        return True
    except (ValueError,TypeError,SyntaxError) as exc:
        if not proposal.get('rolled_back'):
            agent._rollback_proposal(proposal['lengths']);proposal['rolled_back']=True
        agent._recover('solver_protocol',str(exc));return False


def _completion_record(agent,name,value):
    import json
    from pathlib import Path
    path=Path(agent.run_dir)/name;temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');temporary.replace(path)


def _finalize(agent,mode,proposal):
    if mode in ('success','solver_success'):
        actions=['DONE'];description='Submit after main workflow native completion verification'
        if not agent.completion_proposal:
            agent._recover('solver_protocol','Completion has no retained Solver response; supply the original answer before finalizing')
            return None
        response,info=agent.completion_proposal
        if agent.config.get('require_final_answer'):
            from additive.web_answer import validate_answer
            try:
                import json
                validate_answer(json.dumps(json.JSONDecoder().raw_decode(response.rsplit('FINAL_ANSWER_JSON:',1)[1].lstrip())[0]))
            except (ValueError,TypeError,IndexError) as error:
                agent._recover('solver_protocol','Retained completion answer is invalid: '+str(error));return None
    else:
        if not proposal or proposal['actions']!=['FAIL']:return None
        actions=['FAIL'];description='Submit reviewed task failure'
        response,info=proposal['response'],proposal['info']
    gate=agent.bridge.call('propose',value={'actions':actions,'description':description})
    if not gate.get('allowed'):return None
    agent.stopped='visually_accepted' if mode=='success' else 'solver_declared_done'
    agent.bridge.call('halt',reason=agent.stopped)
    _completion_record(agent,'completion-submission.json',{'response':response,'info':info,
        'mode':mode,'verified':mode=='success','returned_to_runner':True,'official_success':None})
    return response,actions,{**info,'suz_status':agent.stopped,'official_success':None}


def execute_main_workflow(agent,instruction,screenshot,stop_before_dispatch=False,**kwargs):
    """Execute until an approved action awaits observation or a gated terminal.

    Returns the original predict tuple. Optional preview stops before native
    dispatch and returns needs_interaction with an unexecuted proposal.
    """
    graph=main_workflow_config(agent.config)
    if not graph:raise RunStop('main workflow configuration required')
    validate_main_host_config(agent.config)
    if agent.config['collaboration_evolution']['mode']!='enforce':raise RunStop('main workflow host requires enforce mode')
    trace=MainWorkflowTrace.begin(agent)
    try:
        state=agent.bridge.call('main_start',value={'hook':'agent_main'})
        if state.get('status') not in ('ready','operation'):raise RunStop('main workflow cannot start: '+str(state))
    except BaseException as error:
        if trace is not None:trace.seal(error=error)
        raise
    identity={key:state[key] for key in ('run_id','frame_id')}
    original_client=agent.client
    bounded=_BoundedClient(agent,original_client,identity['frame_id'],graph['max_model_requests'],trace=trace)
    agent.client=bounded
    external=getattr(agent,'external_critic',None);external_client=getattr(external,'meter',None)
    if external is not None:external.meter=bounded
    seen=set();proposal=None;terminal=None;completed=False
    try:
        for _ in range(graph['max_steps']+2):
            state=agent.bridge.call('main_next',value=identity)
            status=state.get('status')
            if status=='aborted':raise RunStop('main workflow aborted: '+str(state.get('reason')))
            if status=='waiting_observation':
                if not proposal or not proposal.get('dispatched'):raise RunStop('main workflow yielded without native action dispatch')
                result=(proposal['response'],proposal['actions'],{**proposal['info'],'suz_status':'running','official_success':None})
                agent._audit('prediction',{'actions':result[1],'info':result[2],'workflow':identity})
                completed=True
                return result
            if status=='terminal':
                if terminal is None:raise RunStop('main workflow reached terminal without an accepted gate')
                agent._audit('prediction',{'actions':terminal[1],'info':terminal[2],'workflow':identity})
                completed=True
                return terminal
            if status!='operation' or any(state.get(k)!=v for k,v in identity.items()):raise RunStop('invalid main workflow operation identity')
            token=state.get('token');op=state.get('operation')
            if not isinstance(token,str) or token in seen or not isinstance(op,dict):raise RunStop('invalid or replayed main operation')
            seen.add(token);kind=op.get('type')
            audit={**identity,'token':token,**copy.deepcopy(op)}
            agent._audit('main_workflow_host_operation',audit)
            if kind=='role':
                role=op['role'];stage=op.get('stage')
                # main_next has already applied native frame/route/stage retry
                # guards and bound this operation to its single-use token.
                audit['native_main_operation']=True
                audit.setdefault('retry_after_retrieval',False);audit.setdefault('evidence_ids',[])
                outcome='success' if agent._role(role,stage,_workflow=audit) else 'failure'
            elif kind=='solver':
                if proposal and not proposal.get('dispatched') and not proposal.get('rolled_back'):
                    agent._rollback_proposal(proposal['lengths']);proposal['rolled_back']=True
                outcome,proposal=_solver(agent,instruction,screenshot,kwargs)
            elif kind=='review_contract':outcome='success' if _review_contract(agent) else 'failure'
            elif kind=='capture_completion':outcome='success' if _capture_completion(agent,proposal,instruction) else 'failure'
            elif kind=='failure_review':outcome='success' if _failure_review(agent,proposal) else 'failure'
            elif kind=='dispatch':
                if stop_before_dispatch:return {'status':'needs_interaction','executed':False,'proposal':copy.deepcopy(proposal),'workflow':state}
                outcome='success' if _dispatch(agent,proposal) else 'failure'
            elif kind=='finalize':
                terminal=_finalize(agent,op['mode'],proposal);outcome='success' if terminal else 'failure'
            elif kind=='recover':
                reason='Main workflow recovery after unavailable '+op['kind']+'; preserve completed work and inspect current evidence.'
                if op['kind']=='verification_protocol' and agent.config.get('hld_critic'):
                    agent.bridge.call('release_critic',kind='protocol',reason=reason)
                else:
                    if op['kind']=='verification_protocol':agent.bridge.call('reject_verification',reason=reason)
                    agent._recover(op['kind'],reason)
                outcome='success'
            else:raise RunStop('unsupported main workflow operation '+str(kind))
            agent._audit('main_workflow_host_result',{**audit,'outcome':outcome})
            recorded=agent.bridge.call('main_record',value={**identity,'token':token,'outcome':outcome})
            if recorded.get('status')=='aborted':raise RunStop('main workflow record rejected: '+str(recorded.get('reason')))
        raise RunStop('main workflow host step limit')
    finally:
        error=sys.exc_info()[1]
        if proposal and not proposal.get('dispatched') and not proposal.get('rolled_back'):
            agent._rollback_proposal(proposal['lengths']);proposal['rolled_back']=True
        agent.client=original_client
        bounded.close()
        if external is not None:external.meter=external_client
        if trace is not None:
            try:trace.seal(completed=completed,error=error)
            except BaseException as seal_error:
                if error is None:raise RunStop('main workflow trace sealing failed: '+type(seal_error).__name__) from None
