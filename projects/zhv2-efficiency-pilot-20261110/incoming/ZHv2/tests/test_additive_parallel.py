"""Wave isolation, deterministic commits and exact eight-trace learning gates."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from additive.config import make_config
from additive.experiment import run_training_stream, run_heldout, _run_owned
from additive.evolution import Registry
from test_additive_agent import FakeClient, FakeEnv, task


class ParallelTests(unittest.TestCase):
    def factories(self):
        def clients(directory,purpose):return FakeClient()
        def envs(spec):return FakeEnv()
        clients.live=envs.live=False
        return clients,envs

    def test_two_simultaneous_tasks_ordered_results(self):
        barrier=threading.Barrier(2);seen=[];lock=threading.Lock()
        def runner(*args):
            barrier.wait(timeout=4)
            with lock:seen.append((args[3]['task_id'],args[6]['version_id']))
            return _run_owned(*args)
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as d:
            r=run_training_stream(make_config('baseline'),[task(i) for i in range(4)],Path(d)/'train',
                  *self.factories(),concurrency=2,episode_runner=runner,learning_every=8)
            self.assertEqual([x['task_id'] for x in r['results']],['0','1','2','3'])
            self.assertEqual(len(seen),4);self.assertEqual(len(set(v for _,v in seen)),1)

    def test_learning_at_eight_before_ninth_and_no_cross_wave_inflight(self):
        started=[];finished=[];learning=[];lock=threading.Lock()
        def runner(*args):
            with lock:started.append(args[3]['task_id'])
            result=_run_owned(*args)
            with lock:finished.append(args[3]['task_id'])
            return result
        from additive.evolution import LearningFunction
        original=LearningFunction.learn
        def learn(self,batch):
            self_test.assertEqual(set(started),set(finished))
            self_test.assertNotIn('9',started)
            learning.append([t['task_id'] for t in batch])
            return original(self,batch)
        self_test=self
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as d,patch.object(LearningFunction,'learn',learn):
            r=run_training_stream(make_config('full'),[task(i) for i in range(1,10)],Path(d)/'train',
                 *self.factories(),concurrency=2,episode_runner=runner,learning_every=8)
            self.assertEqual(learning,[[str(i) for i in range(1,9)]])
            self.assertEqual(r['pending_training_task_ids'],['9'])

    def test_engineering_skip_does_not_shift_eight_valid_trace_boundary(self):
        started=[];completed=[]
        def runner(*args):
            index=args[3]['task_id'];started.append(index)
            if index=='2':
                case=args[4];case.mkdir(parents=True)
                return dict(task_id=index,arm='full',split='train',status='engineering_failure',
                            official_score=None,error='fixture boot failure',version_id=args[6]['version_id'])
            return _run_owned(*args)
        from additive.evolution import LearningFunction
        original=LearningFunction.learn
        def learn(self,batch):
            completed.append([t['task_id'] for t in batch]);assert '10' not in started
            return original(self,batch)
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as d,patch.object(LearningFunction,'learn',learn):
            r=run_training_stream(make_config('full'),[task(i) for i in range(1,11)],Path(d)/'train',
                  *self.factories(),concurrency=2,episode_runner=runner,learning_every=8)
            self.assertEqual(completed,[['1','3','4','5','6','7','8','9']])
            self.assertEqual(r['results'][1]['skip_kind'],'engineering_skip')

    def test_boundary_no_launch_and_resume_no_replay(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as d:
            p=Path(d)/'train';cfg=make_config('baseline');tasks=[task(i) for i in range(4)]
            calls=[]
            def runner(*args):calls.append(args[3]['task_id']);return _run_owned(*args)
            r=run_training_stream(cfg,tasks,p,*self.factories(),concurrency=2,episode_runner=runner,
                                  stop_at_boundary=lambda:len(calls)>=2)
            self.assertEqual(r['status'],'handover_ready');self.assertEqual(len(calls),2)
            r=run_training_stream(cfg,tasks,p,*self.factories(),concurrency=2,episode_runner=runner,resume=True)
            self.assertEqual(r['status'],'completed');self.assertEqual(len(calls),4)

    def test_parallel_heldout_uses_frozen_registry(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as d:
            cfg=make_config('full');reg=Registry(Path(d)/'registry',cfg)
            before=reg.current();barrier=threading.Barrier(2)
            def runner(*args):barrier.wait(timeout=4);return _run_owned(*args)
            results=run_heldout(cfg,[task(i,'heldout') for i in range(4)],Path(d)/'heldout',
                     *self.factories(),registry=reg,concurrency=2,episode_runner=runner)
            self.assertEqual([r['task_id'] for r in results],['0','1','2','3'])
            self.assertEqual(before,reg.current())


if __name__=='__main__':unittest.main()
