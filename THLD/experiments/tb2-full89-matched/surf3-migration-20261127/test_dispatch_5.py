"""No API/container calls: exercise dispatch limits and storage outage recovery."""
import importlib.util,io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import coordinator_5 as c
class DispatchTest(unittest.TestCase):
    def test_batches_and_checkpoint_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'state').mkdir();(root/'logs').mkdir()
            specs=[dict(task='task'+str(i),base='a' if i<50 else 'b') for i in range(89)]
            (root/'ready.json').write_text(json.dumps(dict(tasks=specs,batches=[dict(base='a',concurrency=2),dict(base='b',concurrency=4)])))
            (root/'CONCURRENCY-5.json').write_text(json.dumps(dict(concurrency=5,deployment_sha256={})))
            (root/'MIGRATION-VERIFIED.json').write_text(json.dumps(dict(deployment_sha256={},docker_root=str(root))))
            launched=[];active=set();snapshots=[]
            class Child:
                def __init__(self,args,**kw):
                    self.task=args[-1];self.stdin=io.BytesIO();self.polls=0
                    launched.append(self.task);active.add(self.task)
                    index=int(self.task[4:]);limit=5
                    assert len(active)<=limit
                    assert all((int(t[4:])<50)==(index<50) for t in active)
                def poll(self):
                    self.polls+=1
                    if self.polls<3:return None
                    active.discard(self.task)
                    (root/'state'/(self.task+'.json')).write_text(json.dumps(dict(task=self.task,phase='finished',reward='1')))
                    return 0
            def checkpoint(path,value):
                snapshots.append(dict(value,launched=len(launched)))
                # One transient progress write failure must pause dispatch only.
                return len(snapshots)!=1
            with patch.object(c,'R',root),patch.object(c.socket,'gethostname',return_value='l20-G8600-V7'),patch.object(c.sys,'stdin',io.StringIO('{"key":"offline-test"}')),patch.object(c.subprocess,'Popen',Child),patch.object(c.time,'sleep'),patch.object(c,'checkpoint',checkpoint),patch.object(c,'capacity',return_value=dict(free_bytes=2**40,free_inodes=10000000)):
                c.main()
            self.assertEqual(launched,[s['task'] for s in specs])
            self.assertEqual(snapshots[0]['launched'],snapshots[1]['launched'])
            self.assertEqual(json.loads((root/'finished.json').read_text())['total'],89)
            self.assertEqual(json.loads((root/'finished.json').read_text())['passed'],89)
            self.assertFalse(active)
if __name__=='__main__':unittest.main()
