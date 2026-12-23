import unittest
from copy import deepcopy
if __package__:
    from .learn61 import fit_review,trace
else:
    from learn61 import fit_review,trace


def trial(i):
    return dict(task=str(i),group=str(i),origin='o',split='train',status='scored',
                trace=dict(requested=True,executed=True,kind='cycle',signal='different_observation'),
                first_action='native',baseline=1,score=1)


class Refit(unittest.TestCase):
    def setUp(self):
        self.rows=[]
        self.hits=[]
        for i in range(5):
            arm=dict(policy=dict(solo='native'),score=1)
            self.rows.append(dict(task=str(i),state='solo',group=str(i),experiment='o',domain='swegym',
                                  split='train',status='matched',parent=arm,child=arm))
            for name in ('parent','child'):
                self.hits.append(dict(task=str(i),arm=name,hits=[
                    dict(kind='cycle',repeat=True),dict(kind='fresh',repeat=False)]))

    def fit(self,*trials):
        return fit_review(self.rows,self.hits,trials)['rules']['swegym']

    def test_risk_is_learned(self):
        self.assertEqual(self.fit(),['cycle'])
        for x in self.hits:
            x['hits'][1]['repeat']=True
        self.assertEqual(self.fit(),[])

    def test_withdraw_on_regression(self):
        t=trial(1)
        self.assertEqual(self.fit(t),['cycle'])
        t['score']=0
        self.assertEqual(self.fit(t),[])
        self.assertEqual(fit_review(self.rows,self.hits,[t],exclude='1')['rules']['swegym'],['cycle'])
        t['status']='error'
        self.assertEqual(self.fit(t),['cycle'])

    def test_action_feedback_matters(self):
        a,b=trial(0),trial(2)
        for t in a,b:
            t['trace']['signal']='repeat'
        self.assertEqual(self.fit(a),['cycle'])
        self.assertEqual(self.fit(a,b),[])
        b['trace']['signal']='different_observation'
        self.assertEqual(self.fit(a,b),['cycle'])

    def test_unbound_or_held_out_never_train(self):
        for fields in [dict(split='validation'),dict(group='x'),dict(origin='x'),dict(first_action='contrast')]:
            with self.assertRaises(ValueError):
                self.fit({**trial(2),**fields})
        with self.assertRaises(ValueError):self.fit(trial(0),trial(0))
        self.rows[0]['split']='validation'
        with self.assertRaises(ValueError):self.fit()

    def test_receipt_binding(self):
        req=dict(event='r6_review_requested',kind='cycle',route='D1',revision=1,anchor='E4')
        o=dict(anchor='E4',revision=2,to='D2',action='switch',accepted=True,**{'from':'D1'})
        action=dict(evidence_id='E5',callId='call',**o)
        ev=[req,dict(event='r6_review_attempt_failed'),dict(event='r6_review_outcome',**o),
            dict(event='r6_review_delivered',**o),dict(event='r6_review_executed',**action),
            dict(event='r6_review_feedback',steps=1,kind='cycle',signal='different_observation',**action),
            dict(event='outcome',evidence=dict(id='E5',semanticRoute='D2',callId='call',complete=True,executed=True))]
        self.assertTrue(trace(ev)['feedback'])
        self.assertFalse(trace(ev[:2])['accepted'])
        for i,k,v in [(2,'anchor','E3'),(4,'revision',3),(4,'callId','x'),(5,'kind','revisit')]:
            bad=deepcopy(ev)
            bad[i][k]=v
            with self.assertRaises(ValueError):trace(bad)
        with self.assertRaises(ValueError):trace(ev[:-1])
        with self.assertRaises(ValueError):trace(ev+[ev[0]])
