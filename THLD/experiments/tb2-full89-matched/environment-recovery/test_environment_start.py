import asyncio,io,json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import environment_start as module

class ReadinessTests(unittest.TestCase):
    def run_probe(self,values):
        tick=[0];count=[0]
        def probe():
            v=values[min(count[0],len(values)-1)];count[0]+=1
            return SimpleNamespace(returncode=0 if v else 1,stdout='29.3' if v else '')
        result=module.wait_ready(timeout=12,probe=probe,sleep=lambda n:tick.__setitem__(0,tick[0]+n),clock=lambda:tick[0])
        return result,count[0]
    def test_three_consecutive(self):self.assertEqual(self.run_probe([True,True,True])[1],3)
    def test_failure_resets_streak(self):self.assertEqual(self.run_probe([True,False,True,True,True])[1],5)
    def test_unhealthy_is_bounded(self):
        with self.assertRaisesRegex(RuntimeError,'readiness deadline'):self.run_probe([False])

class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_serialized_cold_start_releases_after_failure(self):
        active=0;peak=0
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            class Trial:
                def __init__(self,name,fail=False):
                    self.fail=fail;d=root/name;d.mkdir();self.paths=SimpleNamespace(trial_dir=d)
                async def _prepare(self):
                    nonlocal active,peak
                    active+=1;peak=max(peak,active)
                    try:
                        await asyncio.sleep(.03)
                        if self.fail:raise ValueError('fixture failure')
                    finally:active-=1
            class Docker:
                @classmethod
                def preflight(cls):return 'native'
            with patch.object(module,'ROOT',root),patch.object(module,'wait_ready',return_value=[dict(ok=True)]):
                module.install(Trial,Docker)
                outcomes=await asyncio.gather(Trial('a',True)._prepare(),Trial('b')._prepare(),return_exceptions=True)
                self.assertIsInstance(outcomes[0],ValueError);self.assertIsNone(outcomes[1]);self.assertEqual(peak,1)
                self.assertEqual(Docker.preflight(),'native')
                for n in ['a','b']:
                    receipt=json.loads((root/n/'environment-start.json').read_text())
                    self.assertEqual(receipt['solver_seconds'],7200);self.assertTrue(receipt['verifier_unchanged'])

class SchedulerTests(unittest.TestCase):
    def test_adopts_workers_prioritizes_zero_call_repairs_and_preserves_batch_capacity(self):
        import resume
        with tempfile.TemporaryDirectory() as folder:
            original=Path(folder);root=original/'recovery';root.mkdir()
            for path in [original/'state',root/'state',root/'logs']:path.mkdir()
            names=['live-a','live-b','repair-a','repair-b','already-graded','fresh','later-a','later-b','later-c','later-d']
            specs=[dict(task=n,base='50' if i<6 else '39') for i,n in enumerate(names)]
            protocol=dict(tasks=specs,batches=[dict(base='50',concurrency=2),dict(base='39',concurrency=4)])
            (root/'ready.json').write_text(json.dumps(protocol))
            (root/'VERIFIED.json').write_text(json.dumps(dict(repair_tasks=['repair-a','repair-b'],deployment_sha256={})))
            for n in names[:5]:
                state=dict(task=n,phase='solving' if n.startswith('live') else 'finished')
                if n.startswith('repair'):state['engineering_failure']='zero call preflight'
                if n=='already-graded':state['reward']='0'
                (original/'state'/f'{n}.json').write_text(json.dumps(state))
            adopted_live=[True];launched=[];active=set();peaks={'50':0,'39':0}
            class FakeProcess:
                def __init__(self,args,**kwargs):
                    self.task=args[-1];self.stdin=io.BytesIO();active.add(self.task);launched.append(self.task)
                    base=next(s['base'] for s in specs if s['task']==self.task)
                    peers=sum(next(s['base'] for s in specs if s['task']==n)==base for n in active)
                    peers+=2 if adopted_live[0] and base=='50' else 0
                    peaks[base]=max(peaks[base],peers)
                    (root/'state'/f'{self.task}.json').write_text(json.dumps(dict(task=self.task,phase='finished',reward='1')))
                def poll(self):active.discard(self.task);return 0
            def sleep(_seconds):
                adopted_live[0]=False
                for n in ['live-a','live-b']:(original/'state'/f'{n}.json').write_text(json.dumps(dict(task=n,phase='finished',reward='1')))
            with patch.object(resume,'R',root),patch.object(resume,'ORIGINAL',original),patch.object(resume.sys,'stdin',io.StringIO('{"key":"fixture"}')),patch.object(resume,'workers',side_effect=lambda p:{'live-a':{},'live-b':{}} if p==original else {}),patch.object(resume,'alive',side_effect=lambda _:adopted_live[0]),patch.object(resume.subprocess,'Popen',FakeProcess),patch.object(resume.time,'sleep',sleep):
                resume.main()
            self.assertEqual(launched[:3],['repair-a','repair-b','fresh'])
            self.assertFalse(set(launched)&{'live-a','live-b','already-graded'})
            self.assertEqual(peaks,{'50':2,'39':4})
            records=json.loads((root/'results.json').read_text())
            self.assertEqual(len(records),len(names));self.assertEqual(next(x for x in records if x['task']=='already-graded')['reward'],'0')

if __name__=='__main__':unittest.main()
