"""ZH release-screen/format-repair regression tests; no real model or GUI."""
from copy import deepcopy
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from additive.evolution import LearningFunction, Registry
from additive.graph import initial_graph
from test_additive_learning import configuration, trajectory, task_proposal, workflow_proposal, record, Evaluator


class SequenceClient:
    live = False
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
    def complete(self, role, messages):
        self.calls.append((role, deepcopy(messages)))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return deepcopy(reply)


class ZHLearningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(self.temp.cleanup)
    def setup(self, replies, task=False, workflow=True, config=None):
        cfg = config or configuration(task, workflow)
        registry = Registry(Path(self.temp.name) / ('registry-' + str(len(list(Path(self.temp.name).iterdir())))), cfg)
        client = SequenceClient(replies)
        return registry, LearningFunction(cfg, registry, client), client
    def test_invalid_source_repaired_with_original_and_error(self):
        bad = workflow_proposal()
        bad['collaboration_experiences'][0]['sources'][0]['steps'] = [99]
        registry, learner, client = self.setup([bad, workflow_proposal()])
        result = learner.learn([trajectory()])['lanes']['workflow']
        self.assertEqual(result['status'], 'proposed')
        self.assertEqual(result['format_repairs'], 1)
        repair = json.loads(client.calls[1][1][-1]['content'])
        self.assertIn('missing transition', repair['validation_error'])
        self.assertEqual(repair['accepted_source_steps']['train'], [0, 1])
        self.assertEqual(json.loads(client.calls[1][1][-2]['content']), bad)
        self.assertEqual(len(registry.candidates()), 1)
    def test_format_repair_bounded_then_resumes_from_durable_proposal(self):
        bad = {'decision': 'propose', 'collaboration_experiences': []}
        registry, learner, client = self.setup([bad] * 5 + [workflow_proposal()])
        self.assertEqual(learner.learn([trajectory()])['lanes']['workflow']['status'], 'repair_pending')
        self.assertEqual(len(client.calls), 5)
        self.assertEqual(registry.candidates(), [])
        self.assertEqual(registry._read()['repair_queue']['workflow']['status'], 'repair_pending')
        learner = LearningFunction(learner.config, Registry(registry.directory, learner.config), client)
        self.assertEqual(learner.learn([trajectory('next')])['lanes']['workflow']['status'], 'proposed')
        saved = json.loads(client.calls[-1][1][-1]['content'])
        self.assertEqual(saved['saved_proposal']['response'], bad)
        self.assertIn('train', saved['training_trajectories'])
        self.assertEqual(registry._read()['repair_queue']['workflow']['status'], 'resolved')
    def test_unknown_transport_is_never_replayed_even_value_error(self):
        for error in (TimeoutError('unknown POST result'), ValueError('JSON decoding at transport')):
            registry, learner, client = self.setup([error, workflow_proposal()])
            self.assertEqual(learner.learn([trajectory()])['lanes']['workflow']['status'], 'failed')
            self.assertEqual(len(client.calls), 1)
    def test_same_graph_no_change_accepted_and_lesson_retained_as_hypothesis(self):
        graph = initial_graph()
        graph['nodes'].reverse()
        reply = {'decision':'no_change', 'reason':'no evidence for changing behavior', 'graph':graph}
        registry, learner, client = self.setup([reply])
        self.assertEqual(learner.learn([trajectory()])['lanes']['workflow']['status'], 'no_change')
        self.assertEqual(len(client.calls), 1)
        reply['collaboration_experiences'] = [record()]
        registry, learner, client = self.setup([reply])
        out = learner.learn([trajectory()])['lanes']['workflow']
        self.assertEqual(out['status'], 'no_runtime_change')
        self.assertEqual(registry.candidates()[0]['new_experiences'], [record()])
        self.assertEqual(registry.current()['collaboration_experiences'], [])
    def test_changed_graph_no_change_normalized_without_extra_call(self):
        bad = workflow_proposal(); bad['decision'] = 'no_change'
        registry, learner, client = self.setup([bad, workflow_proposal()])
        result = learner.learn([trajectory()])['lanes']['workflow']
        self.assertEqual(result['format_repairs'], 0)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(result['status'], 'proposed')
    def test_predeclared_one_pair_tie_publishes_even_costlier(self):
        cfg=configuration(False, True)
        cfg['validation_tasks'] += [{'task_id':'dev2','split':'development'}, {'task_id':'val2','split':'validation'}]
        registry, learner, _ = self.setup([workflow_proposal()], config=cfg)
        parent=registry.current()
        candidate=learner.learn([trajectory()])['lanes']['workflow']['candidate_id']
        evaluator=Evaluator(lambda t,v:(.5, 10 if v['version_id']!=parent['version_id'] else 1))
        report=learner.evaluate(candidate,evaluator)
        self.assertEqual(report['status'], 'published')
        self.assertEqual([t['task_id'] for t,v in evaluator.calls], ['dev','dev'])
        self.assertEqual(report['score_delta'],0)
        self.assertGreater(report['cost_delta'],0)
        self.assertTrue(report['provisional'])
        self.assertFalse(report['heldout_benefit_proven'])
        self.assertNotEqual(registry.current()['version_id'],parent['version_id'])
    def test_actual_aggregate_regression_rejected(self):
        registry, learner, _=self.setup([workflow_proposal()])
        parent=registry.current()
        candidate=learner.learn([trajectory()])['lanes']['workflow']['candidate_id']
        report=learner.evaluate(candidate,Evaluator(lambda t,v:(1 if v['version_id']==parent['version_id'] else 0,1)))
        self.assertEqual(report['status'],'revision_pending')
        self.assertEqual(registry.current(),parent)
        self.assertEqual(registry._read()['repair_queue']['workflow']['candidate_id'], candidate)
    def test_engineering_after_dispatch_never_replayed_and_not_model_failure(self):
        registry,learner,_=self.setup([workflow_proposal()])
        cid=learner.learn([trajectory()])['lanes']['workflow']['candidate_id']
        class Fail:
            live=False
            calls=0
            def __call__(self,t,v):
                self.calls+=1
                if self.calls==1:return dict(task_id=t['task_id'],version_id=v['version_id'],completed=True,engineering_error=False,score=0,cost=.1)
                raise TimeoutError('model request outcome unknown')
        evaluator=Fail()
        first=learner.evaluate(cid,evaluator)
        self.assertEqual(first['status'],'inconclusive')
        self.assertIn('baseline',first['pairs'][0])
        self.assertNotIn('candidate',first['pairs'][0])
        second=learner.evaluate(cid,evaluator)
        self.assertEqual(second['reason'],'saved_attempt_not_safe_to_replay')
        self.assertEqual(evaluator.calls,2)
        self.assertEqual(learner.pending_evaluations(),[])
    def test_zero_start_retry_once_reuses_completed_baseline(self):
        registry,learner,_=self.setup([workflow_proposal()])
        cid=learner.learn([trajectory()])['lanes']['workflow']['candidate_id']
        class Once:
            live=False
            calls=[]
            def __call__(self,t,v):
                self.calls.append((t['task_id'],v['version_id']))
                if len(self.calls)==2:
                    return dict(task_id=t['task_id'],version_id=v['version_id'],completed=False,
                      engineering_error=True,score=None,cost=0,actual_requests=0,actions=0,
                      environment_clean=True,retry_safe_zero_start=True)
                return dict(task_id=t['task_id'],version_id=v['version_id'],completed=True,engineering_error=False,score=1,cost=.1)
        evaluator=Once()
        self.assertEqual(learner.evaluate(cid,evaluator)['status'],'inconclusive')
        self.assertEqual(learner.pending_evaluations(),[cid])
        report=learner.evaluate(cid,evaluator)
        self.assertEqual(report['status'],'published')
        self.assertEqual(len(evaluator.calls),3)
        self.assertEqual(report['retry_count'],1)
        self.assertEqual(len(report['engineering_attempts']),1)
    def test_crash_between_paired_dispatches_resumes_without_replaying_baseline(self):
        registry, learner, _ = self.setup([workflow_proposal()])
        cid = learner.learn([trajectory()])['lanes']['workflow']['candidate_id']
        evaluator = Evaluator(lambda t, v: (1, 1))
        original = learner._save_evaluation_progress
        def crash_after_baseline(candidate_id, report):
            original(candidate_id, report)
            if report['inflight'] is None and 'baseline' in report['pairs'][0]:
                raise KeyboardInterrupt('simulate process loss after durable outcome')
        with patch.object(learner, '_save_evaluation_progress', crash_after_baseline):
            with self.assertRaises(KeyboardInterrupt):
                learner.evaluate(cid, evaluator)
        self.assertEqual(len(evaluator.calls), 1)
        report = learner.evaluate(cid, evaluator)
        self.assertEqual(report['status'], 'published')
        self.assertEqual(len(evaluator.calls), 2)
        self.assertEqual(report['retry_count'], 0)

    def test_second_zero_start_failure_is_terminal(self):
        registry,learner,_=self.setup([workflow_proposal()])
        cid=learner.learn([trajectory()])['lanes']['workflow']['candidate_id']
        class Fail:
            live=False
            calls=0
            def __call__(self,t,v):
                self.calls+=1
                return dict(task_id=t['task_id'],version_id=v['version_id'],completed=False,
                  engineering_error=True,score=None,cost=0,actual_requests=0,actions=0,
                  environment_clean=True,retry_safe_zero_start=True)
        evaluator=Fail()
        learner.evaluate(cid,evaluator); report=learner.evaluate(cid,evaluator)
        self.assertEqual(report['status'],'inconclusive')
        self.assertFalse(report['retry_eligible'])
        learner.evaluate(cid,evaluator)
        self.assertEqual(evaluator.calls,2)
    def test_fifth_task_inherits_published_graph(self):
        from additive.config import make_solver_seed_config
        from additive.experiment import run_training_stream
        cfg=make_solver_seed_config('full','offline-fixture')
        cfg['validation_tasks']=[{'task_id':'dev','split':'development'},{'task_id':'val','split':'validation'}]
        config=cfg
        seen=[]
        graph=deepcopy(cfg['graph'])
        graph['entry']='plan'
        graph['nodes'].insert(0,dict(id='plan',role='planner',when='always',next='solve'))
        def clients(directory,purpose):
            return SequenceClient([{'decision':'no_change'},dict(decision='propose',
                collaboration_experiences=[record('1')],graph=graph)])
        def environments(task):raise AssertionError('fake runner only')
        clients.live=environments.live=False
        evaluator=Evaluator(lambda t,v:(1,1))
        evaluator.config=cfg
        def runner(config,clients,envs,task,case,purpose,version,stop):
            seen.append(version['graph'])
            (case/'episode').mkdir(parents=True)
            tr=trajectory(task['task_id'])
            (case/'episode/trajectory.json').write_text(json.dumps(tr))
            return dict(task_id=task['task_id'],arm='full',split='train',status='completed',
                official_score=1,cost=1,version_id=version['version_id'])
        tasks=[dict(task_id=str(i),split='train',instruction='save form '+str(i)) for i in range(1,6)]
        result=run_training_stream(cfg,tasks,Path(self.temp.name)/'stream',clients,environments,
                 evaluator=evaluator,episode_runner=runner,learning_every=4)
        self.assertEqual(seen[:4],[cfg['graph']]*4)
        self.assertEqual(seen[4],graph)
        self.assertEqual(result['updates'][0]['evaluations'][0]['status'],'published')


if __name__=='__main__':unittest.main()
