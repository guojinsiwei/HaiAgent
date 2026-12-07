"""Offline execution tests: fake model, fake GUI, zero paid/GUI calls."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from additive.agent import MinimalGUIAgent
from additive.config import ARMS, make_config
from additive.client import MeteredModelClient
from additive.evolution import Registry
from additive.experiment import run_training_stream, run_heldout, EpisodeEvaluator
from additive.prepare import prepare, verify_prepared
from additive.runner import run_episode, OSWorldEnvironment


def workspace_temp():
    root=Path(__file__).resolve().parents[1]/'.test-tmp'
    root.mkdir(exist_ok=True)
    return tempfile.TemporaryDirectory(dir=root)


class FakeClient:
    live=False
    cost=0.01
    def __init__(self, *, stalled=False):
        self.calls=[]
        self.stalled=stalled
    def complete(self,role,messages):
        content=messages[-1]['content']
        payload=json.loads(content if isinstance(content,str) else content[0]['text'])
        self.calls.append((role,copy.deepcopy(payload)))
        if role=='solver':
            return {'action':{'type':'done'} if payload['transitions'] else
                    {'type':'gui','code':'pyautogui.click(10,20)'}}
        if role=='converter':
            return {'app':'editor','surface':'form','facts':['form is open'],'unknowns':[]}
        if role=='monitor':
            return {'verdict':'stalled' if self.stalled else 'progress','reason':'field visible',
                    'old_experiences':'MUST NOT SURVIVE'}
        if role=='planner':
            return {'hypothesis':'edit form','steps':['fill field'],'progress_signal':'field changes',
                    'abandon_when':'field unchanged'}
        if role=='remember':
            return {'records':[{'condition':'form editing','lesson':'check field before submit',
                    'avoid_when':'form already submitted','source_steps':[payload['transitions'][-1]['step']]}]}
        return {'decision':'no_change','reason':'no supported change'}


class FakeEnv:
    live=False
    def __init__(self):self.actions=[];self.closed=False;self.grades=0
    def reset(self,**kw):return {'screenshot':b'fake-first-frame'}
    def step(self,code,**kw):
        self.actions.append(code)
        return {'screenshot':b'fake-next-frame'},888,False,{'hidden_answer':'NEVER EXPOSE'}
    def evaluate(self):self.grades+=1;return 1.0
    def close(self):self.closed=True


def task(index=1,split='train'):
    return {'task_id':str(index),'split':split,'instruction':'edit form',
            'environment_task':{'seed':str(index),'evaluator':{'answer':'SECRET GRADER'}}}


class AdditiveAgentTests(unittest.TestCase):
    def test_all_six_actual_role_sequences_and_prompt_boundaries(self):
        for arm,features in ARMS.items():
            with self.subTest(arm=arm):
                client=FakeClient()
                agent=MinimalGUIAgent(make_config(arm),client)
                action=agent.next_action('edit form',b'first')
                agent.observe_result(b'first',action,b'second')
                agent.next_action('edit form',b'second')
                expected=(['converter','planner'] if features['exploration'] else [])+['solver']
                expected+=(['converter','monitor'] if features['exploration'] else [])
                expected+=(['remember'] if features['local_memory'] else [])+['solver']
                self.assertEqual([r for r,p in client.calls],expected)
                for role,payload in client.calls:
                    self.assertEqual('current_plan' in payload,features['exploration'] and role in ('solver','remember'))
                    self.assertEqual('task_local_experiences' in payload,features['local_memory'] and role in ('solver','planner'))
                    self.assertEqual('cross_task_experiences' in payload,features['task_memory'] and role in ('solver','planner'))
                    self.assertNotIn('collaboration_experiences',payload)
                self.assertNotIn('MUST NOT SURVIVE',json.dumps(client.calls[-1][1]))

    def test_memory_is_ephemeral_and_raw_history_bounded(self):
        client=FakeClient()
        agent=MinimalGUIAgent(make_config('local_memory'),client)
        for _ in range(6):
            action=agent.next_action('edit form',b'first')
            agent.observe_result(b'first',action,b'next')
        self.assertTrue(agent.memory.records)
        self.assertEqual(len(client.calls[-1][1]['transitions']),3)
        agent.reset()
        self.assertFalse(agent.memory.records)
        self.assertFalse(agent.transitions)
        self.assertIsNone(agent.plan)

    def test_exploration_cannot_recycle_monitor_diagnoses(self):
        marker = 'OLD_STEP_ONE_DIAGNOSIS'
        class RepeatsDiagnosis(FakeClient):
            def complete(self, role, messages):
                answer = super().complete(role, messages)
                payload = self.calls[-1][1]
                if role == 'monitor':
                    previous = payload.get('latest_feedback') or {}
                    if len([r for r, _ in self.calls if r == 'monitor']) == 1:
                        answer['reason'] = marker
                    else:
                        answer['reason'] = previous.get('reason', 'current screen')
                return answer
        client = RepeatsDiagnosis()
        agent = MinimalGUIAgent(make_config('exploration'), client)
        for _ in range(7):
            action = agent.next_action('edit form', b'current')
            agent.observe_result(b'current', action, b'current')
        self.assertEqual([t['step'] for t in client.calls[-1][1]['transitions']], [4, 5, 6])
        self.assertNotIn(marker, json.dumps(client.calls))
        self.assertTrue(any(event['output'].get('reason') == marker for event in agent.events))

    def test_changed_graph_changes_calls_only_full(self):
        config=make_config('full')
        changed=copy.deepcopy(config['graph'])
        for node in changed['nodes']:
            if node['role']=='planner':node['when']='always'
        version={'version_id':'changed','graph':changed,'task_experiences':[],
                 'collaboration_experiences':[{'condition':'form','lesson':'repeat plan','avoid_when':''}]}
        client=FakeClient()
        agent=MinimalGUIAgent(config,client,version=version)
        action=agent.next_action('edit form',b'first')
        agent.observe_result(b'first',action,b'next')
        agent.next_action('edit form',b'next')
        self.assertEqual(sum(r=='planner' for r,p in client.calls),2)
        self.assertNotIn('repeat plan',json.dumps(client.calls))
        for arm in ARMS:
            if arm=='full':continue
            with self.assertRaises(ValueError):MinimalGUIAgent(make_config(arm),FakeClient(),version=version)

    def test_task_memory_is_visible_only_when_enabled(self):
        lesson={'condition':'form','lesson':'verify field','avoid_when':'already done','sources':[{'task_id':'old','steps':[1]}]}
        for arm in ARMS:
            config=make_config(arm)
            version={'version_id':'memory','graph':config['graph'],'task_experiences':[lesson],
                     'collaboration_experiences':[]}
            if not config['features']['task_memory']:
                with self.assertRaises(ValueError):MinimalGUIAgent(config,FakeClient(),version=version)
            else:
                client=FakeClient()
                MinimalGUIAgent(config,client,version=version).next_action('edit form',b'frame')
                self.assertIn('verify field',json.dumps(client.calls[-1][1]))

    def test_live_and_undeclared_clients_are_blocked(self):
        live=FakeClient();live.live=True
        for client in (live,object()):
            with self.assertRaises(ValueError):MinimalGUIAgent(make_config('full'),client)
        with self.assertRaises(ValueError):MeteredModelClient(make_config('full'),{},'unused')

    def test_metered_adapter_parses_content_string(self):
        class Meter:
            spent=0.5;calls={1:{}}
            def complete(self,role,payload):return '{"action":{"type":"done"}}'
        client=MeteredModelClient.__new__(MeteredModelClient)
        client.meter=Meter();client.model='test';client.reasoning_effort='low'
        self.assertEqual(client.complete('solver',[])['action']['type'],'done')
        self.assertEqual(client.cost,0.5)
        self.assertEqual(client.actual_requests,1)

    def test_runner_separates_scores_and_records_actual_calls(self):
        with workspace_temp() as temporary:
            env=FakeEnv();client=FakeClient()
            result=run_episode(make_config('baseline'),client,env,task(),Path(temporary)/'run')
            self.assertEqual(result['official_score'],1.0)
            self.assertEqual(result['status'],'agent_done')
            self.assertEqual(env.grades,1)
            self.assertEqual(result['actions'],1)
            trace=json.loads((Path(temporary)/'run/trajectory.json').read_text())
            self.assertEqual(trace['official_score'], 1.0)
            combined=json.dumps([trace['events'],client.calls])
            for forbidden in ('SECRET GRADER','NEVER EXPOSE','official_score','888'):
                self.assertNotIn(forbidden,combined)

    def test_stop_during_model_call_prevents_gui_dispatch(self):
        stopped=[False]
        class Client(FakeClient):
            def complete(self,*args):
                answer=super().complete(*args);stopped[0]=True;return answer
        with workspace_temp() as temporary:
            env=FakeEnv()
            result=run_episode(make_config('baseline'),Client(),env,task(),Path(temporary)/'run',
                               stop_requested=lambda:stopped[0])
            self.assertEqual(result['status'],'paused')
            self.assertFalse(env.actions)
            self.assertEqual(env.grades,0)

    def test_stop_between_roles_prevents_remaining_model_calls(self):
        stopped=[False]
        class Client(FakeClient):
            def complete(self,*args):
                answer=super().complete(*args);stopped[0]=True;return answer
        with workspace_temp() as temporary:
            client=Client();env=FakeEnv()
            result=run_episode(make_config('full'),client,env,task(),Path(temporary)/'run',
                               stop_requested=lambda:stopped[0])
            self.assertEqual(result['status'],'paused')
            self.assertEqual([role for role,_ in client.calls],['converter'])
            self.assertFalse(env.actions)

    def test_osworld_adapter_requires_cpu_inspection(self):
        inspect={'HostConfig':{'Runtime':'runc','DeviceRequests':[],
                 'Devices':[{'PathOnHost':'/dev/kvm','PathInContainer':'/dev/kvm'}]},
                 'Config':{'Env':['NVIDIA_VISIBLE_DEVICES=void']},'Mounts':[]}
        OSWorldEnvironment(object(),container_inspect=inspect)
        for field,value in [('Runtime','nvidia'),('Privileged',True),
                            ('DeviceRequests',[{'Capabilities':[['gpu']]}]),
                            ('Devices',[{'PathOnHost':'/dev/nvidia0'}])]:
            changed=copy.deepcopy(inspect);changed['HostConfig'][field]=value
            with self.assertRaises(ValueError):OSWorldEnvironment(object(),container_inspect=changed)

    def test_invalid_action_repair_is_bounded_and_no_action_replayed(self):
        class Client(FakeClient):
            def complete(self,role,messages):
                self.calls.append(role)
                return {'action':{'type':'gui','code':'import os; os.system("bad")'}}
        with workspace_temp() as temporary:
            env=FakeEnv();client=Client()
            result=run_episode(make_config('baseline'),client,env,task(),Path(temporary)/'run')
            self.assertEqual(result['status'],'model_protocol_failure')
            self.assertEqual(len(client.calls),2)
            self.assertFalse(env.actions)

    def test_preparation_is_inert_and_pinned(self):
        with workspace_temp() as temporary:
            path=Path(temporary)/'prepared'
            plan=prepare(path,'same-model',tasks=[task(1),task('dev','development'),task('val','validation')])
            self.assertEqual(plan['status'],'prepared_not_started')
            self.assertFalse(plan['allow_live'])
            self.assertIsNone(plan['shared_budget'])
            verify_prepared(path)
            config=json.loads((path/'baseline.json').read_text())
            config['limits']['max_steps']+=1
            (path/'baseline.json').write_text(json.dumps(config))
            with self.assertRaises(ValueError):verify_prepared(path)

    def test_preparation_rejects_same_environment_under_split_alias(self):
        training = task('one')
        heldout = {**training, 'task_id': 'alias', 'split': 'heldout'}
        with workspace_temp() as temporary:
            with self.assertRaisesRegex(ValueError, 'duplicate task ID or benchmark instance'):
                prepare(Path(temporary)/'prepared', 'same-model', tasks=[training, heldout])


class AdditiveStreamTests(unittest.TestCase):
    def factories(self, client_type=FakeClient):
        calls=[]
        def clients(directory,purpose):calls.append(purpose);return client_type()
        clients.live=False
        def environments(task):return FakeEnv()
        environments.live=False
        return clients,environments,calls

    def test_fixed_groups_do_not_create_post_task_model_calls(self):
        for arm in ('baseline','exploration','local_memory','exploration_local'):
            with self.subTest(arm=arm),workspace_temp() as temporary:
                clients,environments,calls=self.factories()
                report=run_training_stream(make_config(arm),[task(i) for i in range(9)],
                            Path(temporary)/'stream',clients,environments)
                self.assertEqual(report['status'],'completed')
                self.assertEqual(calls,['episode']*9)
                self.assertFalse(report['updates'])

    def test_eighth_task_triggers_learning_and_published_graph_is_inherited(self):
        class Learns(FakeClient):
            def complete(self,role,messages):
                if role!='learn_workflow':return super().complete(role,messages)
                payload=json.loads(messages[-1]['content'])
                assert all(row['official_score'] == 1.0 for row in payload['training_trajectories'].values())
                graph=payload['graph']
                for node in graph['nodes']:
                    if node['role']=='planner':node['when']='always'
                return {'decision':'propose','graph':graph,'collaboration_experiences':[
                    {'condition':'form','lesson':'reconsider route on each observed frame',
                     'avoid_when':'not a form','sources':[{'task_id':'0','steps':[1]}]}]}
        class Evaluator:
            live=False
            def __call__(self,task,version):
                changed=any(n['role']=='planner' and n['when']=='always' for n in version['graph']['nodes'])
                return {'task_id':task['task_id'],'version_id':version['version_id'],'completed':True,
                        'engineering_error':False,'score':1 if changed else 0,'cost':1}
        config=make_config('full')
        config['validation_tasks']=[{'task_id':'dev','split':'development'},{'task_id':'val','split':'validation'}]
        with workspace_temp() as temporary:
            clients,environments,calls=self.factories(Learns)
            report=run_training_stream(config,[task(i) for i in range(9)],Path(temporary)/'stream',
                                      clients,environments,evaluator=Evaluator(),learning_every=8)
            self.assertEqual(report['status'],'completed')
            self.assertEqual(calls.count('learning'),1)
            self.assertEqual(len(report['updates']),1)
            self.assertEqual(report['updates'][0]['evaluations'][0]['status'],'published')
            self.assertNotEqual(report['results'][0]['version_id'],report['results'][8]['version_id'])
            trace=json.loads((Path(temporary)/'stream/task-0009/episode/trajectory.json').read_text())
            self.assertEqual(sum(e['role']=='planner' for e in trace['events']),2)

    def test_heldout_has_no_learning_and_rejects_seen_tasks(self):
        with workspace_temp() as temporary:
            config=make_config('full')
            registry=Registry(Path(temporary)/'registry',config)
            clients,environments,calls=self.factories()
            results=run_heldout(config,[task('new','heldout')],Path(temporary)/'heldout',
                    clients,environments,registry=registry,training_task_ids=['old'])
            self.assertEqual(len(results),1)
            self.assertEqual(calls,['heldout'])
            with self.assertRaises(ValueError):
                run_heldout(config,[task('old','heldout')],Path(temporary)/'blocked',
                    clients,environments,registry=registry,training_task_ids=['old'])

    def test_two_lanes_publish_with_revalidation_and_both_are_inherited(self):
        class Learns(FakeClient):
            def complete(self,role,messages):
                if role not in ('learn_task','learn_workflow'):return super().complete(role,messages)
                record={'condition':'form','lesson':'check form','avoid_when':'done',
                        'sources':[{'task_id':'0','steps':[1]}]}
                if role=='learn_task':return {'decision':'propose','task_experiences':[record]}
                graph=json.loads(messages[-1]['content'])['graph']
                for node in graph['nodes']:
                    if node['role']=='planner':node['when']='always'
                return {'decision':'propose','collaboration_experiences':[record],'graph':graph}
        class Evaluator:
            live=False
            def __call__(self,task,version):
                improved_graph=any(n['role']=='planner' and n['when']=='always' for n in version['graph']['nodes'])
                score=0.4*bool(version['task_experiences'])+0.4*improved_graph
                return {'task_id':task['task_id'],'version_id':version['version_id'],'completed':True,
                        'engineering_error':False,'score':score,'cost':1}
        config=make_config('full')
        config['validation_tasks']=[{'task_id':'dev','split':'development'},{'task_id':'val','split':'validation'}]
        with workspace_temp() as temporary:
            clients,environments,calls=self.factories(Learns)
            report=run_training_stream(config,[task(i) for i in range(9)],Path(temporary)/'stream',
                                      clients,environments,evaluator=Evaluator(),learning_every=8)
            self.assertEqual([v['status'] for v in report['updates'][0]['evaluations']],['published','published'])
            current=Registry(Path(temporary)/'stream/registry',config).current()
            self.assertTrue(current['task_experiences'])
            self.assertTrue(current['collaboration_experiences'])
            self.assertEqual(report['results'][8]['version_id'],current['version_id'])

    def test_live_factory_blocked_before_it_runs(self):
        calls=[]
        def factory(*args):calls.append(1);raise AssertionError('should not run')
        factory.live=True
        with workspace_temp() as temporary:
            with self.assertRaises(ValueError):
                run_training_stream(make_config('baseline'),[task()],Path(temporary)/'stream',factory,factory)
        self.assertFalse(calls)

    def test_stream_rejects_warm_start_and_heldout_rejects_unpublished_version(self):
        config = make_config('full')
        graph = {'entry':'solver','max_visits':1,'nodes':[
            {'id':'solver','role':'solver','when':'always','next':None}]}
        with workspace_temp() as temporary:
            root = Path(temporary)
            clients, environments, calls = self.factories()
            with self.assertRaisesRegex(ValueError, 'common initial graph'):
                run_training_stream({**config, 'graph':graph}, [task()], root/'train', clients, environments)
            registry = Registry(root/'registry', config)
            unpublished = {**registry.current(), 'graph':graph, 'version_id':'unpublished'}
            with self.assertRaisesRegex(ValueError, 'currently published'):
                run_heldout(config, [task('new','heldout')], root/'heldout', clients, environments,
                            registry=registry, version=unpublished)
            self.assertFalse(calls)

    def test_evaluator_runs_both_snapshots_through_real_runner(self):
        config=make_config('task_memory')
        config['validation_tasks']=[{'task_id':'dev','split':'development'},{'task_id':'val','split':'validation'}]
        with workspace_temp() as temporary:
            clients,environments,calls=self.factories()
            evaluator=EpisodeEvaluator(config,[task('dev','development'),task('val','validation')],
                       Path(temporary)/'eval',clients,environments)
            registry=Registry(Path(temporary)/'registry',config)
            outcome=evaluator(config['validation_tasks'][0],registry.current())
            self.assertTrue(outcome['completed'])
            self.assertEqual(outcome['score'],1.0)
            self.assertEqual(outcome['cost'],0.01)
            self.assertEqual(calls,['evaluation'])


if __name__=='__main__':unittest.main()
