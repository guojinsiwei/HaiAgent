import unittest,copy
from validate81 import *
from test_guard81 import trial
from learn8 import fit as fit8

class Complete(unittest.TestCase):
    def setUp(self):
        self.plan=read('plan-g2.json')
        self.base=dict(round=3,audit={'paired':24},rules=[],fixed={'swegym':'deepen','appworld':'contrast'})
        self.rule=dict(domain='swegym',when=dict(memory='applicable',rival='ready',progress='blocked'),
                       action='contrast',preference={})
    def test_reuse(self):
        jobs,s=schedule(self.plan,self.base,self.base)
        self.assertEqual(len(jobs),16)
        self.assertTrue(all(x['control']==x['learned']==x['r8'] for x in s.values()))
        model=dict(self.base,rules=[self.rule])
        jobs,s=schedule(self.plan,model,model)
        self.assertEqual(len(jobs),20)
        self.assertTrue(all(x['learned']==x['r8'] for x in s.values()))
    def test_different(self):
        jobs,s=schedule(self.plan,dict(self.base,rules=[self.rule]),
                        dict(self.base,rules=[dict(self.rule,action='deepen')]))
        self.assertEqual(len(jobs),24)
        self.assertEqual(sum(x['learned']!=x['r8'] for x in s.values()),4)
    def test_incomplete(self):
        with self.assertRaises(ValueError):
            schedule(self.plan,self.base,dict(self.base,audit={'paired':23}))
    def test_budget_fails_closed(self):
        from unittest.mock import patch
        j={'benchmark':'swegym'}
        with patch.object(engine,'invoke',side_effect=RuntimeError('provider or time limit stop')),patch.object(budget81,'reconcile') as receipt:
            engine.invoke.budget81=False
            budget81.install()
            with self.assertRaises(RuntimeError):engine.invoke(j,{},None)
            receipt.assert_not_called()
        with patch.object(engine,'invoke',side_effect=RuntimeError('solver stopped 1')),patch.object(budget81,'reconcile',side_effect=ValueError('unsettled')):
            engine.invoke.budget81=False
            budget81.install()
            with self.assertRaises(ValueError):engine.invoke(j,{},None)
    def test_source(self):
        self.assertEqual(read('mypy-official.json'),budget81.verified_grade())
        self.assertEqual(read('mypy-official.json')['added_requests'],0)
        self.assertEqual(read('mypy-official.json')['tokens'],12566625)
        self.assertEqual(read('mypy-official.json')['score'],0)
        self.assertEqual(protocol()['campaign'],digest(read('campaign.json')))

if __name__=='__main__':unittest.main()
