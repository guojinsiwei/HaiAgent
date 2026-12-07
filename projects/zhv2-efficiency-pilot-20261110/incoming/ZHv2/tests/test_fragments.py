import json
from pathlib import Path
import tempfile
import unittest
from copy import deepcopy
import sys
sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
from additive.fragments import FragmentEvaluator,freeze
from additive.config import make_solver_seed_config
from additive.agent import MinimalGUIAgent
from additive.evolution import Registry,LearningFunction
from test_zh_learning import SequenceClient
from test_additive_learning import record

class FragmentTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=Path(__file__).parent);self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.cfg=make_solver_seed_config('full','offline-fixture')
        self.cfg['validation_tasks']=[]
        self.registry=Registry(self.root/'train/registry',self.cfg)
        self.parent=self.registry.current()
        self.reply=dict(action=dict(type='gui',code='pyautogui.click(1,2)'),route_verdict='stalled',
            route=dict(hypothesis='try visible field',steps=['click field'],progress_signal='caret',abandon_when='missing'),local_experiences=[])
        a=MinimalGUIAgent(self.cfg,SequenceClient([self.reply]),version=self.parent)
        act=a.next_action('fill field',b'frame0');a.observe_result(b'frame0',act,b'frame1')
        self.trace=a.trajectory('train','fill field','train',True)
        self.case=self.root/'train/task-0001';(self.case/'episode').mkdir(parents=True)
        (self.case/'execution.json').write_text(json.dumps(dict(config=self.cfg,version=self.parent,task=dict(task_id='train',instruction='fill field',split='train'))))
        (self.case/'episode/trajectory.json').write_text(json.dumps(self.trace))
        for i in range(2):(self.case/'episode'/('frame-%03d.png'%i)).write_bytes(('frame%d'%i).encode())
    def make(self,replies=None):
        graph=deepcopy(self.cfg['graph']);graph['entry']='review'
        graph['nodes'].insert(0,dict(id='review',role='monitor',when='always',next='solve'))
        proposal=dict(decision='propose',collaboration_experiences=[record('train')],graph=graph)
        # Real trace has executed source step1, not fixture step0.
        proposal['collaboration_experiences'][0]['sources'][0]['steps']=[1]
        learner=LearningFunction(self.cfg,self.registry,SequenceClient([{'decision':'no_change'},proposal]))
        cid=learner.learn([self.trace])['lanes']['workflow']['candidate_id']
        clients=[]
        def factory(directory,purpose):
            c=SequenceClient(list(replies) if replies is not None else
                [dict(verdict='uncertain',reason='inspect current frame'),self.reply] if len(clients)%2 else [self.reply])
            clients.append(c);return c
        factory.live=False
        def env(*a):raise AssertionError('no GUI or environment allowed')
        env.live=False
        return learner,cid,FragmentEvaluator(self.cfg,[],self.root/'evaluation',factory,env),clients
    def test_single_failed_or_unscored_trace_suffices_and_no_GUI_dispatch(self):
        learner,cid,e,clients=self.make()
        r=learner.evaluate(cid,e)
        self.assertEqual(r['status'],'published')
        self.assertEqual(len(clients),2)
        self.assertEqual(r['pairs'][0]['candidate']['actions'],0)
        self.assertTrue(r['pairs'][0]['candidate']['interaction_required'])
        self.assertFalse(self.registry.candidates()[0]['publication_evidence']['quality_gain_proven'])
    def test_prefix_restoration_is_exact_and_zero_model(self):
        frozen,frame,previous,instruction=freeze(self.case,1)
        self.assertEqual(frozen['context']['transitions'],self.trace['transitions'])
        self.assertEqual(frozen['context']['state']['stalled'],True)
        self.assertEqual(frame,b'frame1');self.assertEqual(previous,b'frame0')
    def test_corrupt_screenshot_is_rejected(self):
        (self.case/'episode/frame-000.png').write_bytes(b'changed')
        with self.assertRaises(ValueError):freeze(self.case,0)
    def test_no_matching_real_fragment_keeps_active_version(self):
        learner,cid,e,_=self.make();(self.case/'episode/frame-000.png').unlink()
        self.assertEqual(learner.evaluate(cid,e)['status'],'inconclusive')
        self.assertEqual(self.registry.current(),self.parent)
    def test_malformed_candidate_is_revision_pending_not_published(self):
        learner,cid,e,_=self.make([{}]*2)
        r=learner.evaluate(cid,e)
        self.assertEqual(r['status'],'revision_pending')
        self.assertEqual(self.registry.current(),self.parent)
    def test_unknown_dispatch_not_replayed(self):
        learner,cid,e,clients=self.make()
        with self.registry._locked():
            s=self.registry._read();s['candidates'][cid]['fragment_progress']=dict(inflight={'side':'baseline'})
            self.registry._write(s)
        self.assertEqual(learner.evaluate(cid,e)['reason'],'unknown_dispatch_not_replayed')
        self.assertEqual(clients,[])
    def test_stream_accepts_fragment_evaluator_without_launching_environment(self):
        from additive.experiment import run_training_stream
        _,_,e,_=self.make()
        def clients(*a):raise AssertionError('empty stream has no requests')
        def env(*a):raise AssertionError('empty stream has no GUI')
        clients.live=env.live=False
        result=run_training_stream(self.cfg,[],self.root/'empty-stream',clients,env,evaluator=e)
        self.assertEqual(result['status'],'completed')

if __name__=='__main__':unittest.main()
