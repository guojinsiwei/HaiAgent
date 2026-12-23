import unittest
from selection10 import select,report

arms=['native','a','b']

def task(i,scores):
    def build(k,x):
        return dict(task=i,status='scored' if x is not None else 'error',score=x,
            job=str(i)+k,environment=i,tokens=10**9 if k=='b' else 1)
    return dict(task=i,domain=['swegym','appworld'][i%2],split='train',
                cases={k:build(k,x) for k,x in zip(arms,scores)})

class Selection(unittest.TestCase):
    def test_only_complete(self):
        rows=[task(i,(0,0,1)) for i in range(4)]+[task(4,(1,None,0))]
        r=select(rows,arms,'native')
        self.assertEqual((r['selected'],r['matched'],r['arms']['b']['won']),('b',4,4))
        self.assertFalse(select(rows[:3],arms,'native')['changed'])
    def test_ties_keep_parent(self):
        rows=[task(i,(i%2,1-i%2,0)) for i in range(6)]
        for k in ['native','a']:self.assertEqual(select(rows,arms,k)['selected'],k)
        self.assertEqual(select([task(i,(1,0,0)) for i in range(4)],arms,'b')['selected'],'native')
    def test_validation_isolation(self):
        x=task(1,(1,0,0))
        with self.assertRaises(ValueError):report([x],arms,'validation')
        with self.assertRaises(ValueError):select([x,x],arms,'native')
        x['cases']['b']['environment']='other'
        with self.assertRaises(ValueError):select([x],arms,'native')
