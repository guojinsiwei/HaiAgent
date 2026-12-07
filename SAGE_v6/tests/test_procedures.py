import json
from hashlib import sha256
import unittest

from sage6 import Reply, Settings
from sage6.workflow import Workflow, default_workflow
from sage6.memory import Goals, Evidence
from sage6.runtime import Episode
from sage6.procedures import execute, validate_procedures
from sage6.session import Halt
from test_workflow import png


def node(op, target=None, when='always', no=None, error=None):
    return dict(op=op,when=when,yes=target,no=target if no is None else no,
                error=target if error is None else error)


class ProcedureTests(unittest.TestCase):
    def test_unshown_evidence_requires_fresh_metered_diagnosis(self):
        image=png();frame=sha256(image).hexdigest()
        class Model:
            def __init__(self):self.n=0;self.seen=[]
            def complete(self,role,state,images):
                self.n+=1;self.seen.append((state,images))
                if state.get('_local_operation'):
                    return Reply(json.dumps(dict(diagnosis='old save',next_step='check current',evidence_frames=['old'])),2,3,'stop')
                return Reply('plan',2,3,'stop')
        spec=default_workflow().to_dict();spec['procedures']['planner']=[node('reason',1),node('invoke')]
        model=Model();episode=Episode('task',None,model,Workflow(spec),Settings(),None)
        episode.frame=image;episode.frame_id=frame;episode.archive.append(('old',b'old'))
        episode.plan_route()
        self.assertEqual(model.n,3)
        self.assertNotIn('available_frames',model.seen[0][0])
        self.assertNotIn('old',model.seen[0][0]['observed_frame_ids'])
        self.assertIn('old',model.seen[1][0]['observed_frame_ids'])
        self.assertTrue(any(p==b'old' for _,p in model.seen[1][1]))
        self.assertEqual(episode.result.project_tokens,15)

    def test_unknown_reference_is_not_rewritten_or_retrieved(self):
        from sage6.procedures import validate_reply
        raw=json.dumps(dict(diagnosis='x',next_step='y',evidence_frames=['missing']))
        with self.assertRaisesRegex(ValueError,'unavailable'):
            validate_reply('reason',raw,{'current'},{'current','old'})

    def test_atomic_split_merge_and_original_obligations(self):
        goals=Goals();goals.initialize(['save document','export PDF']);archive=Evidence(2,8)
        goals.revise([dict(op='split',target='g0',items=['edit text','save file'])],archive)
        self.assertEqual(goals.items['g0']['item'],'save document')
        self.assertEqual(goals.items['g0']['children'],['g2','g3'])
        before=goals.payload()
        with self.assertRaises(ValueError):
            goals.revise([dict(op='split',target='g1',items=['a','b']),
                          dict(op='dependencies',target='g0',requires=['g0'])],archive)
        self.assertEqual(before,goals.payload())
        with self.assertRaises(ValueError):goals.revise([dict(op='merge',targets=['g0','g1'],item='drop export')],archive)
        goals.revise([dict(op='merge',targets=['g2','g3'],item='edit and save')],archive)
        self.assertEqual(goals.items['g0']['children'],['g4'])
        self.assertEqual(set(goals.roots),{'g0','g1'})
        self.assertIn('g2',goals.retired)

    def test_dependencies_prevent_false_completion_and_invalidate_evidence(self):
        goals=Goals();goals.initialize(['edit','export']);archive=Evidence(2,8)
        goals.revise([dict(op='dependencies',target='g1',requires=['g0'])],archive)
        with self.assertRaises(ValueError):
            goals.update([dict(id='g1',status='done',evidence='file exists')],'f',b'f',archive)
        goals.update([dict(id=k,status='done',evidence='checked') for k in ('g0','g1')],'f',b'f',archive)
        goals.update([dict(id='g0',status='pending',evidence='edits lost')],'new',b'n',archive)
        self.assertEqual(goals.items['g1']['status'],'pending')
        self.assertNotIn('g1',archive.milestones)
        with self.assertRaises(ValueError):goals.revise([dict(op='dependencies',target='g0',requires=['g1'])],archive)

    def test_real_blocked_false_self_loop_rejected(self):
        spec=default_workflow().to_dict()
        # This exact shape reached local_limit in every validation task: blocked
        # stayed false, so the potential invoke exit was never taken.
        spec['procedures']['solver']=[node('reason',1,when='blocked',no=0,error=0),node('invoke')]
        with self.assertRaisesRegex(ValueError,'cycle'):
            Workflow(spec)
        operations=[]
        with self.assertRaises(Halt):
            execute(spec['procedures']['solver'],{},lambda c:{'blocked':False},
                    lambda op,c:operations.append(op),lambda c:'final',lambda *a,**k:None)
        self.assertEqual(operations,[])

    def test_explicit_bounded_retry_and_skip_both_terminate(self):
        spec=default_workflow().to_dict()
        program=[node('reason',2,when='blocked',no=2,error=1),
                 node('reason',2),node('invoke')]
        spec['procedures']['solver']=program
        Workflow(spec)
        calls=[]
        def fail(op,c):
            calls.append(op)
            raise ValueError('bad local JSON')
        self.assertEqual(execute(program,{},lambda c:{'blocked':True},fail,
                                 lambda c:'fallback',lambda *a,**k:None),'fallback')
        self.assertEqual(calls,['reason','reason'])
        calls.clear()
        self.assertEqual(execute(program,{},lambda c:{'blocked':False},fail,
                                 lambda c:'skipped',lambda *a,**k:None),'skipped')
        self.assertEqual(calls,[])

    def test_role_interfaces_and_legacy_schema_rejected(self):
        spec=default_workflow().to_dict()
        spec['procedures']['solver']=[node('revise_goals',1),node('invoke')]
        with self.assertRaises(ValueError):Workflow(spec)
        spec=default_workflow().to_dict();spec['version']=2
        with self.assertRaises(ValueError):Workflow(spec)

    def test_real_planner_executes_local_operations_and_counts_every_call(self):
        image=png();frame=sha256(image).hexdigest()
        class Model:
            def __init__(self):self.ops=[]
            def complete(self,role,state,images):
                self.ops.append(state.get('_local_operation','invoke'))
                op=state.get('_local_operation')
                if op=='reason':value=dict(diagnosis='missing save step',next_step='decompose',evidence_frames=[frame])
                elif op=='revise_goals':
                    assert state['checkpoints'][0]['id']=='g0'
                    value=dict(operations=[dict(op='split',target='g0',items=['edit','save'])])
                elif op=='select_evidence':value=dict(frames=[frame],reason='check target')
                else:
                    assert len(state['checkpoints'])==3
                    assert 'diagnosis' in state['local_artifacts']
                    return Reply('Edit then save.',2,3,'stop')
                return Reply(json.dumps(value),2,3,'stop')
        spec=default_workflow().to_dict()
        # Goal IDs remain mandatory for the typed mutation even when evolved
        # context selection omits subgoals from ordinary planning requests.
        spec['memory']['context']['planner']=[]
        spec['procedures']['planner']=[node('reason',1,error=3),node('revise_goals',2,error=3),
                                       node('select_evidence',3),node('invoke')]
        model=Model();episode=Episode('save file',None,model,Workflow(spec),Settings(),None)
        episode.frame=image;episode.frame_id=frame;episode.goals.initialize(['save file'])
        episode.plan_route()
        self.assertEqual(model.ops,['reason','revise_goals','select_evidence','invoke'])
        self.assertEqual(episode.result.project_calls,4)
        self.assertEqual(episode.result.project_tokens,20)
        self.assertEqual(episode.plan,'Edit then save.')

    def test_retrieved_critic_evidence_is_actually_shown(self):
        image=png();frame=sha256(image).hexdigest();old=b'old archive bytes'
        class Model:
            def complete(self,role,state,images):
                if state.get('_local_operation'):
                    return Reply(json.dumps(dict(frames=['old'],reason='earlier save')) ,1,1,'stop')
                self.state=state;self.images=images
                return Reply('{}',1,1,'stop')
        spec=default_workflow().to_dict();spec['procedures']['critic']=[node('select_evidence',1),node('invoke')]
        model=Model();episode=Episode('task',None,model,Workflow(spec),Settings(),None)
        episode.frame=image;episode.frame_id=frame;episode.archive.append(('old',old))
        episode.request('critic',dict(phase='review'))
        self.assertEqual(set(model.state['observed_frame_ids']),{'old',frame})
        self.assertTrue(any(data==old for _,data in model.images))
        self.assertEqual(episode.critic_shown,{'old',frame})

    def test_criteria_bypass_local_procedure_and_call_limit_is_shared(self):
        class Model:
            def __init__(self):self.states=[]
            def complete(self,role,state,images):
                self.states.append(state)
                return Reply(json.dumps(dict(diagnosis='x',next_step='y',evidence_frames=[])),1,1,'stop')
        spec=default_workflow().to_dict();spec['procedures']['critic']=[node('reason',1),node('invoke')]
        model=Model();episode=Episode('original',None,model,Workflow(spec),Settings(max_calls=1),None)
        episode.request('critic',dict(phase='criteria',original_task='original'),images=[])
        self.assertNotIn('_local_operation',model.states[0])
        episode.frame=png();episode.frame_id=sha256(episode.frame).hexdigest()
        with self.assertRaises(Halt):episode.request('critic',dict(phase='review'))
        self.assertEqual(len(model.states),1)


if __name__=='__main__':unittest.main()
