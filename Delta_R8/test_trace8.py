from copy import deepcopy
import unittest

if __package__:
    from .trace8 import trace
else:
    from trace8 import trace


class Trace(unittest.TestCase):
    def setUp(self):
        f=dict(memory='applicable',rival='ready',progress='unknown')
        self.c=dict(domain='swegym',at='context',arm='contrast',rules=[
            dict(domain='swegym',when=f,action='deepen',preference={})])
        k=dict(route='D1',anchor='E2',revision=1)
        m=dict(id='M1',decision='apply')
        d=dict(**k,at='context',features=f,action='contrast',memories=[m],arm='contrast',
               observations=['E2'],contextHash='a'*64,preference={})
        ev=dict(tool='read',executed=True,complete=True,semanticRoute='D1',before='sha256:x',after='sha256:x')
        self.log=[
          dict(event='train_decision',action='native'),
          dict(event='outcome',evidence=dict(**ev,id='E2',callId='a')),
          dict(event='r7_decision',**d),
          dict(event='r7_prediction',**d,trial=dict(tool='read',locator='sample.py',axis='target',basis='E2',memory=m)),
          dict(event='r8_memory_link',**k,basis='E2',memory=m,assessment='cited',source_ids=['E2']),
          dict(event='r7_delivered',**d,messageId='x'),
          dict(event='outcome',evidence=dict(**ev,id='E3',callId='b',command='read {"path":"sample.py"}')),
          dict(event='r7_observed',**k,id='E3',callId='b',tool='read'),
          dict(event='r7_reconsider',anchor='E2',revision=1,id='E3'),
          dict(event='r7_route_decision',anchor='E2',revision=2,observation='E3',
               action='switch',result='refute',to='D2',**{'from':'D1'})]

    def test_chain(self):
        r=trace(self.c,self.log)
        self.assertEqual(r['actual'],'contrast')
        self.assertTrue(all(r[k] for k in ('proposed','cited','delivered','observed','reviewed')))
        self.assertIsNone(trace(self.c,self.log[:2])['actual'])
        self.assertFalse(trace(self.c,self.log[:6])['observed'])
        self.assertFalse(trace(self.c,self.log[:8])['reviewed'])

    def test_learned(self):
        self.c['arm']='learned'
        d=self.log[2]
        d.update(arm='learned',action='deepen')
        self.assertEqual(trace(self.c,self.log[:3])['actual'],'deepen')
        self.c['rules']=[]
        with self.assertRaises(ValueError):
            trace(self.c,self.log[:3])
        d['action']='continue'
        self.assertEqual(trace(self.c,self.log[:3])['actual'],'continue')

    def test_malformed(self):
        for i,key,value in [(2,'action','deepen'),(4,'source_ids',['E3']),(4,'memory',None),
                            (7,'callId','a'),(9,'observation','E2'),(9,'action','stay')]:
            log=deepcopy(self.log)
            log[i][key]=value
            with self.assertRaises(ValueError):
                trace(self.c,log)
        self.log[6]['evidence']['command']='read {"sample.py":"unrelated"}'
        with self.assertRaises(ValueError):
            trace(self.c,self.log)
