"""Replay the recorded HTTP failure offline, without touching any sandbox or API."""
import tempfile,time,unittest
from unittest.mock import patch
import retry400 as r
import gateway400 as g
class Retry(unittest.TestCase):
    def setUp(self):
        self.fail=r.events(r.OLD/'physical.jsonl')[-1]
        self.job=r.read(r.OLD/'job.json')
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.audit=r.P(root.name)
        self.q=dict(role='solver',number=17,max_tokens=16384,messages=[dict(role='user',content='test')],tools=[])
        self.state=dict(seen=set(),spent=0.,count=16,decisions=13,deadline=time.monotonic()+60)
        self.sent=[]
    def drive(self,ok=True):
        def submit(folder,meta,cfg,msg,deadline):
            self.sent.append((meta,r.serial(msg)))
            if ok and len(self.sent)>1:
                return {'id':'reply'},dict(meta,event='ok',uid='second',charge=.01)
            return None,dict(self.fail,**meta)
        with patch.object(g,'call',submit),patch.object(g.time,'sleep'):
            return g.respond(self.job,self.audit,False,self.state,self.q)
    def test_recover(self):
        self.assertEqual(self.drive(),{'id':'reply'})
        self.assertEqual([m['physical'] for m,b in self.sent],[17,18])
        self.assertEqual(len(set(b for m,b in self.sent)),1)
        self.assertEqual(self.state['decisions'],14)
        self.assertAlmostEqual(self.state['spent'],self.fail['charge']+.01)
        self.assertEqual(len(r.events(self.audit/'host-ledger.jsonl')),3)
        self.assertEqual([m['temperature'] for m,b in self.sent],[.3,.3])
        with self.assertRaisesRegex(ValueError,'bad logical'):self.drive()
    def test_repeat_fails(self):
        with self.assertRaisesRegex(RuntimeError,'HTTP 400'):self.drive(False)
        self.assertEqual(len(self.sent),2)
    def test_hard_limits(self):
        self.state['count']=399
        with self.assertRaisesRegex(RuntimeError,'budget limit'):self.drive()
        self.assertEqual(len(self.sent),1)
    def test_explicit_rejection(self):
        self.fail['error']='HTTP 400 Invalid tool_call_id'
        with self.assertRaisesRegex(RuntimeError,'Invalid tool'):self.drive()
        self.assertEqual(len(self.sent),1)
    def test_no_other_error(self):
        for change in [dict(http=403),dict(usage={'total_tokens':1}),dict(attempt=2),
                       dict(request_id=None),dict(finished=self.fail['started']),dict(completion_id='recorded')]:
            self.assertFalse(g.retry_generic_400(dict(self.fail,**change)))
if __name__=='__main__':unittest.main()
