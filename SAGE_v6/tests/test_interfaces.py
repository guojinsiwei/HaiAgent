"""Regression tests for candidate boundaries and actual runner integration."""
import json
import tempfile
import unittest
from pathlib import Path
from sage6 import Settings, Reply, Trace
from sage6.runtime import Episode
from sage6.workflow import Workflow, default_workflow
from sage6.memory import Goals, Evidence
from sage6.evolution import Trial
from sage6.experiment import run_case
from sage6.core import merge_config
from test_workflow import png


class InterfaceTests(unittest.TestCase):
    def test_impossible_exit_rejected(self):
        spec=default_workflow().to_dict()
        spec['routes']['advance'][0]['yes']=0
        with self.assertRaises(ValueError):Workflow(spec)

    def test_nonterminal_dead_end_rejected(self):
        spec=default_workflow().to_dict()
        spec['routes']['advance'][1]['no']=None
        with self.assertRaises(ValueError):Workflow(spec)

    def test_converter_reentry_rejected(self):
        spec=default_workflow().to_dict()
        spec['routes']['begin'][1].update(when='replan',yes=0)
        with self.assertRaises(ValueError):Workflow(spec)

    def test_malformed_candidates_are_validation_errors(self):
        for spec in [None,[],{'version':True},dict(default_workflow().to_dict(),strategies=[])]:
            with self.subTest(spec=spec),self.assertRaises(ValueError):Workflow(spec)

    def test_nested_config_is_not_aliased(self):
        spec=default_workflow().to_dict();merged=merge_config({'graph':spec},{})
        merged['graph']['routes']['begin'][0]['yes']=99
        self.assertEqual(spec['routes']['begin'][0]['yes'],1)

    def test_policy_round_trip_and_duplicate_fields(self):
        spec=default_workflow().to_dict();spec['strategies']['planner']={'horizon':'next_checkpoint'}
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'p.json';p.write_text(json.dumps(spec,ensure_ascii=False),encoding='utf8')
            self.assertEqual(Workflow.load(p).identity,Workflow(spec).identity)
            p.write_text('{"version":1,"version":1}',encoding='utf8')
            with self.assertRaises(ValueError):Workflow.load(p)

    def test_same_observation_does_not_accumulate_stalls(self):
        g=Goals();g.initialize(['a']);a=Evidence(1,1)
        g.update([],'frame',b'x',a,observation=1)
        g.update([],'frame',b'x',a,observation=1)
        self.assertEqual(g.idle,1)
        g.update([dict(id='g0',status='blocked',evidence='obstacle')],'frame',b'x',a,observation=2)
        self.assertEqual(g.idle,2)
        snapshot=g.payload();snapshot[0]['status']='done'
        self.assertEqual(g.items['g0']['status'],'blocked')

    def test_evicted_milestones_need_evidence(self):
        e=Episode('task',None,None,default_workflow(),Settings(),None)
        e.goals.initialize(['a','b']);e.archive=Evidence(1,1)
        for i in range(2):
            e.goals.update([dict(id=f'g{i}',status='done',evidence='done')],str(i),b'x',e.archive)
        self.assertTrue(e.signals()['evidence_missing'])

    def test_evicted_evidence_can_be_reobserved(self):
        g=Goals();g.initialize(['a','b']);archive=Evidence(1,1)
        for i in range(2):
            g.update([dict(id=f'g{i}',status='done',evidence='seen')],str(i),b'x',archive)
        g.update([dict(id='g0',status='done',evidence='seen again')],'new',b'y',archive)
        self.assertEqual(g.items['g0']['frame'],'new')
        self.assertEqual(dict(archive)['new'],b'y')

    def test_critic_criteria_input_is_independent(self):
        class Model:
            def complete(self,role,state,images):
                self.seen=state
                return Reply('{}',1,1)
        spec=default_workflow().to_dict();spec['strategies']['critic']={'inspection':'milestone_first'}
        m=Model();e=Episode('original',None,m,Workflow(spec),Settings(),None)
        e.plan='biased plan';e.monitor_result={'evidence':'claim'}
        e.request('critic',{'phase':'criteria','original_task':'original'},images=[])
        self.assertNotIn('plan',m.seen);self.assertNotIn('monitor',m.seen)
        self.assertEqual(m.seen['original_task'],'original')
        self.assertEqual(m.seen['strategy'],{})

    def test_unknown_usage_cannot_be_a_trial(self):
        with self.assertRaises(ValueError):Trial('t','validation','p','c',1,None,1)
        with self.assertRaises(ValueError):Trial('t','validation','p','c',True,2,1)

    def test_case_runner_to_trial_and_cleanup(self):
        class Desktop:
            action_space='pyautogui'
            def __init__(self):self.controller=self;self.closed=False
            def reset(self,**kw):return {'screenshot':png()}
            def get_screenshot(self):return png()
            def execute_python_command(self,*a,**k):return {'status':'success','returncode':0}
            def step(self,command,**kw):
                if command not in {'DONE','FAIL','WAIT'}:self.execute_python_command(command)
                return {'screenshot':png()},0,command in {'DONE','FAIL'},{}
            def evaluate(self):return 1.0
            def close(self):self.closed=True
        class Model:
            settings=Settings(max_actions=2)
            def __init__(self):self.closed=False
            def complete(self,role,state,images):
                if role=='converter':v={'obligations':['click'],'constraints':[]}
                elif role=='planner':return Reply('Click once.',1,1)
                elif role=='solver':return Reply('pyautogui.click(10,10)',1,1)
                else:v=dict(progress=True,replan=False,evidence='clicked',checkpoints=[dict(id='g0',status='done',evidence='clicked')])
                return Reply(json.dumps(v),1,1)
            def close(self):self.closed=True
        with tempfile.TemporaryDirectory() as d:
            env=Desktop();m=Model();trace=Trace(Path(d)/'case')
            grade=run_case({'id':'t','instruction':'click'},lambda _:env,lambda _:m,
                           trace=trace,settings=m.settings,split='validation',case_version='fixture')
            self.assertEqual(grade['status'],'graded')
            self.assertTrue(env.closed and m.closed)
            trial=Trial.from_run(trace.directory)
            self.assertEqual(trial.score,1)
            grade['project_tokens']+=1
            (trace.directory/'grade.json').write_text(json.dumps(grade))
            with self.assertRaises(ValueError):Trial.from_run(trace.directory)
