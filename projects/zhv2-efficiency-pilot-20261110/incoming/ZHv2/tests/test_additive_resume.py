"""No-replay task-boundary continuation tests."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from additive.config import make_config
from additive.experiment import run_training_stream
from test_additive_agent import FakeClient, FakeEnv, task


class ResumeTests(unittest.TestCase):
    def test_completed_tasks_are_preserved_without_replay(self):
        calls=[]
        def clients(directory,purpose):calls.append(str(directory));return FakeClient()
        def envs(spec):return FakeEnv()
        clients.live=envs.live=False
        config=make_config('baseline');tasks=[]
        for i in range(3):
            row=task();row['task_id']='t'+str(i)
            row['environment_task']={**row['environment_task'],'fixture_variant':i}
            tasks.append(row)
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as d:
            p=Path(d)/'run'
            first=run_training_stream(config,tasks,p,clients,envs,stop_at_boundary=lambda:len(calls)>=1)
            self.assertEqual(first['status'],'handover_ready');self.assertEqual(len(first['results']),1)
            original=(p/'task-0001/episode/result.json').read_bytes()
            second=run_training_stream(config,tasks,p,clients,envs,resume=True)
            self.assertEqual(second['status'],'completed');self.assertEqual(len(calls),3)
            self.assertEqual(original,(p/'task-0001/episode/result.json').read_bytes())
            self.assertEqual(len(second['results']),3)

    def test_unreconciled_directory_is_not_replayed(self):
        def clients(directory,purpose):raise AssertionError('must not call model')
        def envs(spec):raise AssertionError('must not start GUI')
        clients.live=envs.live=False
        config=make_config('baseline');tasks=[task()]
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as d:
            p=Path(d)/'run'
            run_training_stream(config,tasks,p,clients,envs,stop_at_boundary=lambda:True)
            (p/'task-0001').mkdir()
            with self.assertRaisesRegex(ValueError,'unreconciled'):
                run_training_stream(config,tasks,p,clients,envs,resume=True)

    def test_pending_training_traces_survive_resume_to_eighth_task(self):
        closed=[]
        class Env(FakeEnv):
            def close(self):closed.append(1);super().close()
        def clients(directory,purpose):return FakeClient()
        def envs(spec):return Env()
        clients.live=envs.live=False
        config=make_config('full');tasks=[task(i) for i in range(1,10)]
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as d:
            p=Path(d)/'run'
            first=run_training_stream(config,tasks,p,clients,envs,stop_at_boundary=lambda:len(closed)>=3,learning_every=8)
            self.assertEqual(len(first['pending_training_task_ids']),3)
            result=run_training_stream(config,tasks,p,clients,envs,resume=True,learning_every=8)
            self.assertEqual(len(closed),9);self.assertEqual(len(result['updates']),1)
            self.assertEqual(result['pending_training_task_ids'],['9'])


if __name__=='__main__':unittest.main()
