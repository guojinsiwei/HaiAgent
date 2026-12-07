"""Offline protocol tests for the matched campaign; no GUI or API calls."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch


class MatchedTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root/'matched-plan.json').write_text(json.dumps(dict(tasks=[],train=['t'],test=[],development=['v'])))
        fake = types.SimpleNamespace(ROOT=self.root,write=lambda p,v:None)
        spec = importlib.util.spec_from_file_location('matched_under_test',Path(__file__).with_name('matched_learning.py'))
        self.m = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,{'regression':fake,'fcntl':types.SimpleNamespace()}):
            spec.loader.exec_module(self.m)

    def tearDown(self):
        self.temp.cleanup()

    def test_score_loss_cannot_be_bought_with_tokens(self):
        a,b = types.SimpleNamespace(identity='a'),types.SimpleNamespace(identity='b')
        old = dict(task_id='v',split='validation',policy_id='a',comparison_key='x',score=1,tokens=100,episode_status='done')
        new = dict(old,policy_id='b',score=0,tokens=1)
        self.assertFalse(self.m.assess(a,b,[old],[new])['approved'])
        new.update(score=1,tokens=50)
        self.assertTrue(self.m.assess(a,b,[old],[new])['approved'])
        new['comparison_key']='different'
        with self.assertRaises(ValueError):self.m.assess(a,b,[old],[new])

    def test_training_leakage_and_missing_pair_rejected(self):
        a,b=types.SimpleNamespace(identity='a'),types.SimpleNamespace(identity='b')
        old=dict(task_id='t',split='validation',policy_id='a',comparison_key='x',score=0,tokens=1,episode_status='done')
        new=dict(old,policy_id='b',score=1)
        self.m.PLAN['development']=['t']
        with self.assertRaises(ValueError):self.m.assess(a,b,[old],[new])
        self.m.PLAN['train']=[]
        with self.assertRaises(ValueError):self.m.assess(a,b,[old],[])

    def test_existing_intent_never_replays_unknown_attempt(self):
        import hashlib
        job=dict(out='learning/v4/task',arm='v4')
        (self.root/'jobs').mkdir()
        (self.root/'jobs'/(hashlib.sha256(job['out'].encode()).hexdigest()+'.json')).write_text('{}')
        self.m.runner.check_stop=lambda:None
        with patch.object(self.m.subprocess,'Popen') as proc:
            with self.assertRaises(FileNotFoundError):self.m.episode(job)
            proc.assert_not_called()

    def test_graph_override_reaches_v4_executor(self):
        # Execute the real runner against stubs to exercise the policy seam.
        import ast
        source=Path(__file__).with_name('regression.py').read_text()
        tree=ast.parse(source)
        function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='one_job')
        seen={}
        class Graph:
            @staticmethod
            def from_dict(v):seen['graph']=v;return v
        module=types.SimpleNamespace(__name__='sage3',Graph=Graph,Trace=lambda p:types.SimpleNamespace(directory=p),Settings=lambda **k:k)
        experiment=types.SimpleNamespace(run_case=lambda *a,**k:seen.update(split=k['split'],seed=k['seed']) or {})
        maintenance=types.SimpleNamespace(RepairPolicy=lambda **k:k)
        importer=types.SimpleNamespace(import_module=lambda n:{'sage3':module,'sage3.experiment':experiment,'sage3.maintenance':maintenance}[n])
        gui=types.SimpleNamespace(install_action_validation=lambda **k:None,protect_gui_commands=lambda x:x)
        env=dict(configure=lambda:None,check_stop=lambda:None,importlib=importer,
            CONFIG=dict(v4_graph={'default':1},settings={'seconds':1},repair={},seed=2302,role_output_caps={}),
            ROOT=self.root,signal=types.SimpleNamespace(SIGALRM=1,SIGTERM=2,signal=lambda *a:None,alarm=lambda x:None),
            wz7_env=types.SimpleNamespace(verify_cleanup=lambda p:None),write=lambda *a:None,json=json)
        exec(compile(ast.Module(body=[function],type_ignores=[]),'<runner-test>','exec'),env)
        with patch.dict(sys.modules,{'shared_gui':gui}):
            env['one_job'](dict(arm='v4',graph={'candidate':2},out='attempt',task={},split='train'))
        self.assertEqual(seen,dict(graph={'candidate':2},split='train',seed=0))


if __name__=='__main__':unittest.main()
