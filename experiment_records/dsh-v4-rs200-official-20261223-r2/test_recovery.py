"""Untrusted partial tool output is never replayed. Run on the native Linux host."""
import unittest, tempfile, time, sys
from unittest.mock import patch
from pathlib import Path

@unittest.skipIf(sys.platform=='win32','host gate needs Unix sockets')
class TestRecover(unittest.TestCase):
    def setUp(self):
        import fork_gate as g
        self.g=g
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d=Path(tmp.name)/'audit'
        self.d.mkdir()
        g.save(self.d/'solver-start.json',dict(monotonic=time.monotonic()))
        self.j=dict(wall=7200,arm='high',task='x',id='abc',phase='formal')
        self.q=dict(messages=[dict(role='user',content='task')],role='solver',number=1,max_tokens=16384,tools=[])
        self.s=g._state(7200)
        self.calls=[]
        for key,obj in [('_plan',dict(id='local')),('held',lambda:False),('B',self.d.parent)]:
            x=patch.object(g,key,obj)
            x.start();self.addCleanup(x.stop)

    def cut(self,d,state,meta,msg):
        self.calls.append((meta,msg))
        return None,dict(uid='x',body_sha='sha',posted=True,event='error',error='output_limit',
                         tokens=17000,finish_reason='length',done=True)

    def test_next_turn(self):
        def answer(d,state,meta,msg):
            if not self.calls:return self.cut(d,state,meta,msg)
            self.calls.append((meta,msg))
            return {'calls':[]},dict(uid='z',body_sha='next',posted=True,event='ok')
        with patch.object(self.g,'_call',answer):
            self.assertEqual(self.g._respond(self.j,self.d,False,self.s,self.q),{'calls':[]})
        self.assertEqual(self.s['decisions'],2)
        self.assertEqual([m['step'] for m,_ in self.calls],[0,1])
        self.assertEqual([m['temperature'] for m,_ in self.calls],[1.6,1.6])
        self.assertEqual(self.calls[1][1]['messages'][:-1],self.q['messages'])

    def test_no_extra_after_200(self):
        self.s['decisions']=199
        with patch.object(self.g,'_call',self.cut),self.assertRaises(self.g.Limit):
            self.g._respond(self.j,self.d,False,self.s,self.q)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.s['decisions'],200)
    def test_double_cut(self):
        with patch.object(self.g,'_call',self.cut),self.assertRaises(self.g.Limit):
            self.g._respond(self.j,self.d,False,self.s,self.q)
        self.assertEqual(len(self.calls),2)

    def bad(self,d,state,meta,msg):
        self.calls.append((meta,msg))
        return None,dict(uid='y',body_sha='t',posted=True,http=200,unknown=False,event='error',
             error='invalid_tool_json',tool_json_error={'offset':12},tokens=23373,finish_reason='tool_calls',done=True)
    def test_bad_then_valid(self):
        def answer(d,state,meta,msg):
            if not self.calls:return self.bad(d,state,meta,msg)
            self.calls.append((meta,msg))
            return {'calls':['corrected']},dict(uid='n',body_sha='new',posted=True,event='ok')
        with patch.object(self.g,'_call',answer):
            self.assertEqual(self.g._respond(self.j,self.d,False,self.s,self.q),{'calls':['corrected']})
        self.assertEqual([m['step'] for m,_ in self.calls],[0,1])
        self.assertEqual(self.s['decisions'],2)
        self.assertIn('valid JSON',self.calls[1][1]['messages'][-1]['content'])
        self.assertEqual([m['temperature'] for m,_ in self.calls],[1.6,1.6])
    def test_repeated_bad(self):
        with patch.object(self.g,'_call',self.bad),self.assertRaisesRegex(RuntimeError,'repeated invalid'):
            self.g._respond(self.j,self.d,False,self.s,self.q)
        self.assertEqual(len(self.calls),2)
    def test_bad_on_last(self):
        self.s['decisions']=199
        with patch.object(self.g,'_call',self.bad),self.assertRaisesRegex(self.g.Limit,'solver_turns'):
            self.g._respond(self.j,self.d,False,self.s,self.q)
        self.assertEqual(self.s['decisions'],200)
        self.assertEqual(len(self.calls),1)

    def test_both_counted(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        transport=Mock(side_effect=[
          (None,dict(event='error',uid='first',posted=True,body_sha='first',charge=.078,tokens=23373,unknown=False,
                     http=200,done=True,finish_reason='tool_calls',error='invalid_tool_json',tool_json_error={'offset':12})),
          ({'calls':['valid']},dict(event='ok',uid='second',posted=True,body_sha='second',charge=.052,tokens=23089,unknown=False,http=200))])
        with patch.object(self.g,'_client',SimpleNamespace(call=transport),create=True),patch.object(self.g,'_bound',0.):
            response=self.g._respond(self.j,self.d,False,self.s,self.q)
            self.assertEqual(response['calls'],['valid'])
            self.assertEqual((self.s['count'],self.s['decisions'],self.s['tokens']),(2,2,46462))
            self.assertAlmostEqual(self.g.spent(),.130)
            self.assertAlmostEqual(self.s['spent'],.130)
            self.assertFalse((self.d/'device'/'tools.jsonl').exists())
