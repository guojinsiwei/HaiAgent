import json
import tempfile
import unittest
from pathlib import Path
from io import BytesIO
from PIL import Image
from sage6 import Reply, Settings, Trace, run
from sage6.workflow import Workflow, default_workflow
from sage6.memory import Evidence, Goals
from sage6.evolution import Trial, assess, experience, evolve


def png():
    out=BytesIO();Image.new('RGB',(40,40),'white').save(out,format='PNG');return out.getvalue()


class WorkflowTests(unittest.TestCase):
    def test_conditional_planning_and_cycle_rejected_before_execution(self):
        p=default_workflow();calls=[]
        p.dispatch('advance',lambda:{'replan':False},calls.append,lambda *a,**k:None)
        self.assertEqual(calls,['monitor'])
        calls=[];p.dispatch('advance',lambda:{'replan':True},calls.append,lambda *a,**k:None)
        self.assertEqual(calls,['monitor','planner'])
        spec=p.to_dict();spec['routes']['advance'][0]['yes']=0;spec['routes']['advance'][0]['when']='replan'
        with self.assertRaisesRegex(ValueError,'cycle'):
            Workflow(spec)

    def test_milestone_survives_recent_eviction_and_invalidates(self):
        a=Evidence(2,2);g=Goals();g.initialize(['save file'])
        g.update([dict(id='g0',status='done',evidence='saved')],'old',b'old',a)
        for i in range(5):a.append((str(i),bytes([i])))
        self.assertIn('old',dict(a))
        with self.assertRaises(ValueError):g.validate(dict(progress=True,replan=False,evidence='x',checkpoints=[dict(id='invented',status='done',evidence='x')]))
        g.update([dict(id='g0',status='blocked',evidence='file absent')],'new',b'new',a)
        self.assertNotIn('old',dict(a))

    def test_strategy_only_candidate_is_comparable(self):
        a=default_workflow();spec=a.to_dict();spec['strategies']['critic']={'inspection':'milestone_first'};b=Workflow(spec)
        old=Trial('t','validation',a.identity,'same',1,100,1,'verified')
        new=Trial('t','validation',b.identity,'same',1,90,1,'verified')
        self.assertTrue(assess(a,b,[old],[new])['approved'])
        with self.assertRaises(ValueError):assess(a,b,[old],[new],['t'])

    def test_learning_selects_development_candidate_and_alternates_pairs(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);training=root/'train';training.mkdir()
            parent=default_workflow();spec=parent.to_dict();spec['strategies']['planner']={'horizon':'next_checkpoint'}
            (training/'result.json').write_text(json.dumps(dict(run_id='run',split='train',task_id='learn',graph=parent.to_dict(),graph_id=parent.identity,comparison_key='conditions',status='action_limit',project_tokens=100)))
            (training/'grade.json').write_text(json.dumps(dict(run_id='run',task_id='learn',status='graded',cleaned=True,project_tokens=100,score=0)))
            (training/'events.jsonl').write_text(json.dumps(dict(event='policy_node',active=True,policy_id=parent.identity))+'\n')
            child=Workflow(spec);order=[]
            def evaluate(t,p):
                order.append((t,p.identity))
                return Trial(t,'validation',p.identity,t,1,90 if p.identity==child.identity else 100,2,'verified')
            review=evolve(parent,[training],['a','b'],lambda state:dict(workflow=spec,hypothesis='Reduce repeated planning'),evaluate,root/'search')
            self.assertTrue(review['approved'])
            self.assertTrue(review['requires_confirmation'])
            self.assertFalse(review['production_ready'])
            self.assertEqual(order,[('a',parent.identity),('a',child.identity),('b',child.identity),('b',parent.identity)])
            self.assertEqual(Workflow.load(root/'search/selected.json').identity,child.identity)
            selected=json.loads((root/'search/selected.json').read_text())
            self.assertTrue(selected['development_only'])
            self.assertFalse(selected['production_ready'])

    def test_real_runtime_five_roles_and_evidence(self):
        class Env:
            def observe(self):return png()
            def execute(self,action):pass
        class Model:
            settings=Settings(max_actions=5)
            def __init__(self):self.roles=[];self.n=0
            def complete(self,role,state,images):
                self.roles.append(role)
                if role=='converter':value={'obligations':['click target'],'constraints':[]}
                elif role=='planner':return Reply('Click and check.',1,1,'stop')
                elif role=='solver':
                    self.n+=1
                    return Reply("pyautogui.click(10,10)" if self.n==1 else 'computer.terminate(status="success", answer="done")',1,1,'stop')
                elif role=='monitor':value=dict(progress=True,replan=False,evidence='target selected',checkpoints=[dict(id='g0',status='done',evidence='target selected')])
                elif state['phase']=='criteria':value={'criteria':[dict(requirement='click target',target='target',check='selected')]}
                else:value=dict(accept=True,evidence='selected',checks=[dict(criterion=0,satisfied=True,evidence='selected',frames=[state['current_frame_id']])])
                return Reply(json.dumps(value),1,1,'stop')
        with tempfile.TemporaryDirectory() as d:
            m=Model();trace=Trace(Path(d)/'run')
            result=run('click target',Env(),m,settings=m.settings,trace=trace,task_id='t',split='train',case_version='v')
            self.assertEqual(result.status,'verified',result.detail)
            self.assertEqual(m.roles.count('planner'),1)
            self.assertEqual(set(m.roles),{'converter','planner','solver','monitor','critic'})
            (trace.directory/'grade.json').write_text(json.dumps(dict(run_id=trace.run_id,task_id='t',status='graded',cleaned=True,score=1,project_tokens=result.project_tokens)))
            self.assertTrue(experience(trace.directory)['segments'])
            saved=json.loads((trace.directory/'result.json').read_text());saved['split']='test'
            spec=default_workflow().to_dict()
            spec['strategies']['planner']={'horizon':'next_checkpoint'}
            other=Trace(Path(d)/'candidate')
            second=run('click target',Env(),Model(),settings=m.settings,trace=other,
                       graph=Workflow(spec),task_id='t',split='train',case_version='v')
            candidate=json.loads((other.directory/'result.json').read_text())
            self.assertEqual(second.status,'verified')
            self.assertEqual(candidate['comparison_key'],saved['comparison_key'])
            self.assertNotEqual(candidate['graph_id'],saved['graph_id'])
            (trace.directory/'result.json').write_text(json.dumps(saved))
            with self.assertRaises(ValueError):experience(trace.directory)


if __name__=='__main__':unittest.main()
