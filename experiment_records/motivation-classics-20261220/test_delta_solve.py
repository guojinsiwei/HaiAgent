"""Network-free integration tests with the actual frozen planner and mini agent."""
import json,tempfile,unittest
from pathlib import Path
from delta_solve import run,POLICY

SUBMIT="echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT && git add -A && git diff --cached"

class Sandbox:
    name="mock"
    def __init__(self,*args):self.commands=[]
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def patch(self):return "patch\n" if "echo fix" in self.commands else ""
    def step(self,cmd,timeout):
        self.commands.append(cmd)
        out="hello" if cmd!=SUBMIT else "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT\npatch\n"
        return dict(output=out,returncode=0)

class Client:
    def __init__(self,*args,**kwargs):self.spent=0
    def ask(self,msg,t,step,role='solver',limit=4096):
        assert t==.3 and limit==4096
        if role=='solver':
            assert 'Delta structured task context' in msg[-1]['content']
            command=['ls','pwd','cat test','echo fix',SUBMIT,SUBMIT][step]
            return "CHECK\n"+chr(96)*3+"bash\n"+command+"\n"+chr(96)*3
        if role=='critic':
            assert json.loads(msg[-1]['content'])['working_diff']=='patch\n'
            return json.dumps(dict(decision='revise',checks=[],new_gaps=[],next_step='verify'))
        if role=='semantic_planner':
            return json.dumps({"task_model":{"problem":"repair","environment":"env","unknowns":[]},"new_routes":[{"hypothesis":"h1","mechanism":"m1","target":"test","steps":["inspect input","repair and test"],"progress_signal":"changes","abandon_when":"contradictions","evidence_ids":["E1"],"evaluation":{"suitability":0.8,"disposition":"retain","reason":"fit","evidence_ids":["E1"]}}],"existing_evaluations":{},"reason":"evidence","evidence_ids":["E1"]})
        raise AssertionError(role)

class TestDelta(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
    def solve(self,client):
        item=dict(task='fake',role='target',goal='Repair bug.',image_id='fake',commit='fake')
        plan=dict(id='fake',config={},tasks=['fake'],policy=POLICY)
        try:return run(item,'delta','',self.folder,plan,client_cls=client,world_cls=Sandbox)
        except Exception:
            if (self.folder/'driver.stderr').exists():print((self.folder/'driver.stderr').read_text())
            raise
    def test_solver(self):
        result=self.solve(Client)
        events=[json.loads(s) for s in (self.folder/'events.jsonl').read_text().splitlines()]
        self.assertEqual(result['status'],'Submitted')
        self.assertEqual(result['roles'],dict(semantic_planner=1,solver=6,critic=2))
        self.assertEqual(result['tools'],5)
        self.assertTrue(any(e.get('active_route')=='D1' for e in events),str([e.get('events') for e in events]))
        self.assertEqual(sum(e['type']=='refusal' for e in events),1)
        self.assertEqual((self.folder/'submission.diff').read_text().strip(),'patch')
        self.assertEqual(self.solve(None),result)
    def test_role_failure(self):
        class Failure(Client):
            def ask(self,*args,**kwargs):
                if kwargs['role']=='semantic_planner':raise RuntimeError('no connection')
                return super().ask(*args,**kwargs)
        with self.assertRaisesRegex(RuntimeError,'no connection'):self.solve(Failure)
        self.assertFalse((self.folder/'solved.json').exists())
        self.assertEqual(json.loads((self.folder/'failed.json').read_text())['actions'],3)

if __name__=='__main__':unittest.main()
