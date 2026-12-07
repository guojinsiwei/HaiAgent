"""Same single-Solver start, real inline mechanisms, and graph publication path."""
import copy
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from additive.config import ARMS,make_config,validate_config
from additive.graph import initial_graph,solver_seed_graph
from additive.agent import MinimalGUIAgent,ProtocolFailure
from additive.evolution import Registry,LearningFunction
from additive.prepare import prepare,verify_prepared
from test_additive_agent import FakeClient,workspace_temp
from test_additive_agent import FakeEnv,task
from additive.experiment import run_training_stream
from test_additive_learning import Client,Evaluator,trajectory,record


def cfg(arm):return make_config(arm,design='solver_seed_v1')
def route():return {'hypothesis':'edit form','steps':['fill field'],
                   'progress_signal':'field populated','abandon_when':'field missing'}


class SeedClient(FakeClient):
    def __init__(self,records=False):super().__init__();self.records=records;self.messages=[]
    def complete(self,role,messages):
        self.messages.append((role,copy.deepcopy(messages)))
        value=super().complete(role,messages)
        if role=='solver':
            value.update(route=route(),route_verdict='progress',local_experiences=[])
            payload=self.calls[-1][1]
            if self.records and payload.get('transitions'):
                value['local_experiences']=[{'condition':'edit form','lesson':'verify field before submit',
                    'avoid_when':'readonly','source_steps':[payload['transitions'][-1]['step']]}]
        return value


class SeedTests(unittest.TestCase):
    def test_all_six_start_with_exactly_one_solver_and_no_hidden_helper_call(self):
        for arm in ARMS:
            client=SeedClient();agent=MinimalGUIAgent(cfg(arm),client)
            self.assertEqual(agent.version['graph'],solver_seed_graph())
            action=agent.next_action('edit form',b'first');agent.observe_result(b'first',action,b'next')
            agent.next_action('edit form',b'next')
            self.assertEqual([x[0] for x in client.calls],['solver','solver'])

    def test_fifth_and_sixth_have_identical_pre_evolution_inputs(self):
        clients=[]
        for arm in ['task_memory','full']:
            client=SeedClient();agent=MinimalGUIAgent(cfg(arm),client)
            a=agent.next_action('edit form',b'first');agent.observe_result(b'first',a,b'next')
            agent.next_action('edit form',b'next');clients.append(client)
        self.assertEqual(clients[0].messages,clients[1].messages)

    def test_exploration_is_solver_inline_and_disabled_route_never_leaks(self):
        for arm,enabled in [('baseline',False),('exploration',True)]:
            c=SeedClient();a=MinimalGUIAgent(cfg(arm),c);v=a.next_action('edit form',b'1')
            a.observe_result(b'1',v,b'2');a.next_action('edit form',b'2')
            self.assertEqual(a.plan is not None,enabled)
            self.assertEqual('route_review_required' in c.calls[-1][1],enabled)
            self.assertEqual('current_plan' in c.calls[-1][1],enabled)
            self.assertNotIn('route',a.transitions[0]['action'])

    def test_local_memory_is_grounded_retrieved_and_cleared_on_reset(self):
        c=SeedClient(records=True);a=MinimalGUIAgent(cfg('local_memory'),c)
        v=a.next_action('edit form',b'1');a.observe_result(b'1',v,b'2')
        a.next_action('edit form',b'2');a.next_action('edit form',b'3')
        self.assertIn('verify field',json.dumps(c.calls[-1][1]))
        self.assertEqual(len(a.memory.records),1);a.reset();self.assertEqual(a.memory.records,[])

    def test_disabled_memory_drops_unsolicited_experiences(self):
        c=SeedClient(records=True);a=MinimalGUIAgent(cfg('baseline'),c)
        v=a.next_action('edit form',b'1');a.observe_result(b'1',v,b'2');a.next_action('edit form',b'2')
        self.assertEqual(a.memory.records,[]);self.assertNotIn('task_local_experiences',c.calls[-1][1])

    def test_future_step_annotation_rejection_is_atomic(self):
        a=MinimalGUIAgent(cfg('full'),SeedClient())
        with self.assertRaises(ValueError):
            a._seed_annotations({'route':route(),'route_verdict':'progress','local_experiences':[
                {'condition':'edit','lesson':'fabrication','avoid_when':'','source_steps':[1]}]}, {'transitions':[]})
        self.assertIsNone(a.plan);self.assertEqual(a.memory.records,[])

    def test_mature_start_is_rejected_even_for_full(self):
        with self.assertRaisesRegex(ValueError,'Solver-only'):
            validate_config({**cfg('full'),'graph':initial_graph()})

    def test_learning_can_add_monitor_from_solver_only_evidence_publish_and_inherit(self):
        config=cfg('full');config['validation_tasks']=[{'task_id':'dev','split':'development'},{'task_id':'val','split':'validation'}]
        graph={'entry':'check','max_visits':32,'nodes':[
            {'id':'check','role':'monitor','when':'has_transition','next':'solve'},
            {'id':'solve','role':'solver','when':'always','next':None}]}
        client=Client(task={'decision':'no_change','reason':'fixture'},workflow={
            'decision':'propose','graph':graph,'collaboration_experiences':[record()]})
        trace=trajectory();trace['events']=[{'role':'solver','node':'solve','output':{}}]
        with workspace_temp() as d:
            reg=Registry(Path(d)/'registry',config);learning=LearningFunction(config,reg,client)
            result=learning.learn([trace]);candidate=result['lanes']['workflow']['candidate_id']
            self.assertEqual(reg.current()['graph'],solver_seed_graph())
            evaluator=Evaluator(lambda task,v:(1 if len(v['graph']['nodes'])>1 else 0,1))
            self.assertEqual(learning.evaluate(candidate,evaluator)['status'],'published')
            c=SeedClient();a=MinimalGUIAgent(config,c,version=reg.current())
            action=a.next_action('edit form',b'1');a.observe_result(b'1',action,b'2');a.next_action('edit form',b'2')
            self.assertEqual([x[0] for x in c.calls],['solver','monitor','solver'])
            self.assertIn('inline_capabilities',json.loads(next(messages for role,messages in client.calls if role=='learn_workflow')[-1]['content']))

    def test_preparation_pins_design_and_rejects_cross_arm_profile_drift(self):
        with workspace_temp() as d:
            p=Path(d)/'prepared';prepare(p,'glm-5.3-flash',design='solver_seed_v1')
            self.assertEqual(verify_prepared(p)['design'],'solver_seed_v1')
            v=json.loads((p/'full.json').read_text());v.pop('design');(p/'full.json').write_text(json.dumps(v))
            with self.assertRaises(ValueError):verify_prepared(p)

    def test_all_arms_cross_eighth_task_without_bootstrapping_helpers(self):
        for arm in ARMS:
            clients=[]
            def factory(directory,purpose):
                client=SeedClient(records=True);clients.append((purpose,client));return client
            def environments(spec):return FakeEnv()
            factory.live=environments.live=False
            with workspace_temp() as d:
                report=run_training_stream(cfg(arm),[task(i) for i in range(1,10)],
                    Path(d)/'train',factory,environments,concurrency=2,learning_every=8)
                self.assertEqual(report['status'],'completed')
                expected=1 if arm in ('task_memory','full') else 0
                self.assertEqual(len(report['updates']),expected)
                learning=[c for purpose,c in clients if purpose=='learning']
                if learning:
                    self.assertEqual([r for r,_ in learning[0].calls],
                        ['learn_task','learn_workflow'] if arm=='full' else ['learn_task'])
                for purpose,client in clients:
                    if purpose=='episode':self.assertEqual([r for r,_ in client.calls],['solver','solver'])

    def test_eighth_task_publication_controls_ninth_task_roles(self):
        graph={'entry':'check','max_visits':32,'nodes':[
            {'id':'check','role':'monitor','when':'has_transition','next':'solve'},
            {'id':'solve','role':'solver','when':'always','next':None}]}
        class ProposalClient:
            live=False
            def complete(self,role,messages):
                if role=='learn_task':return {'decision':'no_change','reason':'fixture'}
                payload=json.loads(messages[-1]['content']);tid=payload['new_task_ids'][0]
                steps=[x['step'] for x in payload['training_trajectories'][tid]['transitions']]
                return {'decision':'propose','graph':graph,'collaboration_experiences':[
                    {'condition':'edit form','lesson':'check latest outcome','avoid_when':'',
                     'sources':[{'task_id':tid,'steps':steps}]}]}
        for improves in [False,True]:
            with self.subTest(improves=improves),workspace_temp() as d:
                episodes=[]
                def clients(directory,purpose):
                    if purpose=='learning':return ProposalClient()
                    client=SeedClient();episodes.append(client);return client
                def envs(spec):return FakeEnv()
                clients.live=envs.live=False
                config=cfg('full');config['validation_tasks']=[{'task_id':'dev','split':'development'},
                                                              {'task_id':'val','split':'validation'}]
                evaluator=Evaluator(lambda task,v:(int((len(v['graph']['nodes'])>1)==improves),1))
                report=run_training_stream(config,[task(i) for i in range(1,10)],Path(d)/'train',
                    clients,envs,evaluator=evaluator,concurrency=2,learning_every=8)
                for client in episodes[:8]:self.assertEqual([r for r,_ in client.calls],['solver','solver'])
                self.assertEqual([r for r,_ in episodes[8].calls],
                    ['solver','monitor','solver'] if improves else ['solver','solver'])
                self.assertEqual(report['updates'][0]['evaluations'][0]['status'],
                    'published' if improves else 'revision_pending')


if __name__=='__main__':unittest.main()
