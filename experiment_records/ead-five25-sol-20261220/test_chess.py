"""Offline failure replay from the four real chess receipts, plus synthetic next reply."""
import tempfile,time,unittest
from unittest.mock import patch
import retry_chess as r
from retry_chess import gateway as g

class Chess(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a=r.P(tmp.name)
        self.rows=r.tail()
        self.job=r.read(r.OLD/'job.json')
        self.state=dict(seen=set(),spent=0.,count=271,decisions=195,deadline=time.monotonic()+600)
        self.q=dict(role='solver',number=271,max_tokens=16384,messages=[dict(role='user',content='offline fixture')],tools=[])
        self.seen=[]
    def play(self,history):
        def send(folder,meta,cfg,msg,deadline):
            self.seen.append((meta,r.serial(msg)))
            if len(self.seen)<=len(history):return None,history[len(self.seen)-1]
            return dict(content='mock'),dict(uid='mock',posted=True,body_sha=self.rows[0]['body_sha'],event='ok',charge=.01)
        with patch.object(g,'call',send),patch.object(g.time,'sleep'):
            return g.respond(self.job,self.a,False,self.state,self.q)
    def test_four_receipts(self):
        self.assertEqual(self.play(self.rows),{'content':'mock'})
        self.assertEqual([m['post_ordinal']for m,_ in self.seen],[1,2,2,2,3])
        self.assertEqual([m['physical']for m,_ in self.seen],[272,273,274,275,276])
        self.assertEqual(len(set(b for m,b in self.seen)),1)
        self.assertEqual(self.state['decisions'],196)
        self.assertAlmostEqual(self.state['spent'],sum(x['charge']for x in self.rows)+.01)
        self.assertEqual([m['attempts_used'] for m in r.events(self.a/'host-ledger.jsonl')[1:]],[1,1,1,2,3])
        with self.assertRaisesRegex(ValueError,'bad logical'):self.play([])
    def test_repeated_anomaly(self):
        with self.assertRaisesRegex(RuntimeError,'unexplained output'):self.play([self.rows[-1]]*4)
        self.assertEqual(len(self.seen),4)
    def test_posted_eof_counts(self):
        with self.assertRaisesRegex(RuntimeError,'EOF'):self.play([dict(self.rows[1],posted=True)]*4)
        self.assertEqual([m['post_ordinal']for m,_ in self.seen],[1,2,3,4])
    def test_handshake_limit(self):
        with self.assertRaisesRegex(RuntimeError,'EOF'):self.play([self.rows[1]]*4)
        self.assertEqual(len(self.seen),4)
    def test_global_limit(self):
        self.state['count']=399
        with self.assertRaisesRegex(RuntimeError,'budget limit'):self.play([self.rows[1]])
        self.assertEqual(len(self.seen),1)
    def test_budget(self):
        self.state['spent']=50
        with self.assertRaisesRegex(RuntimeError,'budget limit'):self.play([])
        self.assertFalse(self.seen)
    def test_deadline(self):
        self.state['deadline']=time.monotonic()-1
        with self.assertRaisesRegex(TimeoutError,'wall'):self.play([])
        self.assertFalse(self.seen)
    def test_body_change(self):
        with self.assertRaisesRegex(RuntimeError,'drift'):self.play([self.rows[0],dict(self.rows[1],body_sha='changed')])
if __name__=='__main__':unittest.main()
