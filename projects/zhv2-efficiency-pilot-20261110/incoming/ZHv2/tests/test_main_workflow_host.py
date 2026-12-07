"""Main-workflow host boundaries with synthetic clients and no GUI/network."""
import copy
import os
import sys
from pathlib import Path
import types
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'yz_source'))
if os.name=='nt' and 'fcntl' not in sys.modules:
    shim=types.ModuleType('fcntl')
    def forbidden(*args,**kwargs):raise AssertionError('Linux accounting locking is unavailable in offline host tests')
    shim.flock,shim.LOCK_EX,shim.LOCK_UN=forbidden,2,8;sys.modules['fcntl']=shim
from python.main_workflow_execution import _BoundedClient,_solver,_dispatch,execute_main_workflow,validate_main_host_config
from python.runtime import RunStop

class MainHostTests(unittest.TestCase):
    def agent(self):
        agent=types.SimpleNamespace(config={'structured_context':True,'adaptive_recovery':True,'active_verification':True,
            'collaboration_evolution':{'mode':'enforce','workflow':{'hook':'agent_main','max_steps':8,'max_model_requests':4}}},
            actions=[],observations=[],cots=[],goal_policy_v061=False,external_critic=None,
            screen_size=(100,100),instruction='inspect editor',completion_proposal=None)
        agent.audit=[];agent._audit=lambda event,data:agent.audit.append((event,copy.deepcopy(data)))
        def rollback(lengths):
            for values,length in zip((agent.actions,agent.observations,agent.cots),lengths):del values[length:]
        agent._rollback_proposal=rollback;agent._recover=lambda *args:None
        agent.client=types.SimpleNamespace(complete=lambda *args:'synthetic')
        return agent

    def test_actual_transport_attempts_are_bounded_and_hook_restored(self):
        agent=self.agent()
        class Meter:
            def __init__(self):self.sent=0
            def _complete_once(self,role,payload):self.sent+=1;return 'ok'
            def complete(self,role,payload):
                self._complete_once(role,payload);return self._complete_once(role,payload)
        meter=Meter();bounded=_BoundedClient(agent,meter,'F1',3)
        try:
            bounded.complete('solver',{})
            with self.assertRaisesRegex(RunStop,'request limit'):bounded.complete('critic',{})
            self.assertEqual(meter.sent,3)
        finally:bounded.close()
        self.assertNotIn('_complete_once',meter.__dict__)
        self.assertEqual(meter.complete('solver',{}),'ok')

    def test_model_cap_counts_protocol_calls_in_fake_client(self):
        agent=self.agent();bounded=_BoundedClient(agent,agent.client,'F1',1)
        bounded.complete('planner',{})
        with self.assertRaises(RunStop):bounded.complete('critic',{})

    def test_solver_done_rolls_back_unexecuted_history(self):
        agent=self.agent();agent.bridge=types.SimpleNamespace(call=lambda *args,**kwargs:{'payload':{}})
        def predict(*args,**kwargs):
            agent.actions.append('unexecuted');agent.observations.append('frame');agent.cots.append('thought')
            return 'done',['DONE'],{}
        agent._main_solver_once=predict
        outcome,proposal=_solver(agent,'inspect',b'frame',{})
        self.assertEqual(outcome,'done');self.assertTrue(proposal['rolled_back'])
        self.assertEqual((agent.actions,agent.observations,agent.cots),([],[],[]))

    def test_native_action_rejection_rolls_back(self):
        agent=self.agent();agent.actions=['not executed']
        agent.bridge=types.SimpleNamespace(call=lambda *args,**kwargs:{'allowed':False,'reason':'native rejection'})
        proposal={'actions':['WAIT'],'info':{},'lengths':(0,0,0)}
        self.assertFalse(_dispatch(agent,proposal));self.assertEqual(agent.actions,[])

    def test_preview_stops_before_propose_and_preserves_pending_boundary(self):
        agent=self.agent();calls=[];sequence=iter([
            {'status':'ready','run_id':'r','frame_id':'F1'},
            {'status':'operation','run_id':'r','frame_id':'F1','token':'s','operation':{'type':'solver'}},
            {'payload':{}},
            {'status':'ready'},
            {'status':'operation','run_id':'r','frame_id':'F1','token':'a','operation':{'type':'dispatch'}}])
        agent.bridge=types.SimpleNamespace(call=lambda op,**values:(calls.append(op),copy.deepcopy(next(sequence)))[1])
        agent._main_solver_once=lambda *args,**kwargs:('inspect',['WAIT'],{})
        result=execute_main_workflow(agent,'inspect',b'frame',stop_before_dispatch=True)
        self.assertEqual(result['status'],'needs_interaction');self.assertFalse(result['executed'])
        self.assertNotIn('propose',calls)

    def test_unknown_operation_and_token_replay_stop_without_fallback(self):
        agent=self.agent();sequence=iter([{'status':'ready','run_id':'r','frame_id':'F1'},
            {'status':'operation','run_id':'r','frame_id':'F1','token':'s','operation':{'type':'shell'}}])
        agent.bridge=types.SimpleNamespace(call=lambda *args,**kwargs:next(sequence))
        with self.assertRaisesRegex(RunStop,'unsupported main'):execute_main_workflow(agent,'inspect',b'frame')

    def test_replaced_and_aborted_solver_proposals_never_enter_next_history(self):
        agent=self.agent();incoming=[]
        operations=iter([{'type':'solver'},{'type':'solver'},{'type':'invalid'}]);serial=0
        def call(op,**kwargs):
            nonlocal serial
            if op=='main_start':return {'status':'ready','run_id':'r','frame_id':'F1'}
            if op=='context':return {'payload':{'frame_id':'F1'}}
            if op=='main_record':return {'status':'ready'}
            if op=='main_next':
                serial+=1
                return {'status':'operation','run_id':'r','frame_id':'F1','token':str(serial),'operation':next(operations)}
            self.fail('unexpected operation '+op)
        agent.bridge=types.SimpleNamespace(call=call)
        def predict(*args,**kwargs):
            incoming.append(len(agent.actions))
            agent.actions.append('unexecuted');agent.observations.append('image');agent.cots.append('thought')
            return 'wait',['WAIT'],{}
        agent._main_solver_once=predict
        with self.assertRaisesRegex(RunStop,'unsupported main'):execute_main_workflow(agent,'inspect',b'frame')
        self.assertEqual(incoming,[0,0]);self.assertEqual((agent.actions,agent.observations,agent.cots),([],[],[]))

    def test_operation_token_replay_cannot_repeat_role(self):
        agent=self.agent();roles=[]
        step={'status':'operation','run_id':'r','frame_id':'F1','token':'same',
              'operation':{'type':'role','role':'converter','stage':None}}
        sequence=iter([{'status':'ready','run_id':'r','frame_id':'F1'},step,{'status':'ready'},step])
        agent.bridge=types.SimpleNamespace(call=lambda *args,**kwargs:copy.deepcopy(next(sequence)))
        agent._role=lambda *args,**kwargs:(roles.append(args),True)[1]
        with self.assertRaisesRegex(RunStop,'replayed main'):execute_main_workflow(agent,'inspect',b'frame')
        self.assertEqual(len(roles),1)

    def test_invalid_main_config_fails_before_client(self):
        cfg=self.agent().config;cfg['adaptive_recovery']=False
        with self.assertRaisesRegex(ValueError,'requires structured_context'):validate_main_host_config(cfg)

if __name__=='__main__':unittest.main()
