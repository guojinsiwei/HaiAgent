import unittest
if __package__:
    from .guard81 import fit, forecast, follow_through, path
    from .test_guard81 import trial, MOVING
    from .test_learn8 import decision
else:
    from guard81 import fit, forecast, follow_through, path
    from test_guard81 import trial, MOVING
    from test_learn8 import decision

class Sequential(unittest.TestCase):
    def test_context_review_requires_real_followup(self):
        r=trial(0,cited=False)['candidate']
        r.update(outcome='support',observation='E22')
        log=[dict(event='r7_route_decision',observation='E22',to='D1'),
             dict(event='outcome',evidence=dict(semanticRoute='D1',executed=True,complete=True))]
        self.assertFalse(follow_through(log[:1],r))
        self.assertFalse(follow_through([log[0],dict(event='semantic_planner_started'),log[1]],r))
        self.assertIsNone(path(r))
        r['followed']=follow_through(log,r)
        self.assertEqual(path(r),'context_review')
        log[1]['evidence']['semanticRoute']='D2'
        self.assertFalse(follow_through(log,r))
        self.assertIsNone(path(dict(r,outcome='unreported')))

    def test_savings(self):
        r=[trial(i,scores=(1,1)) for i in range(2)]
        self.assertEqual(decision(fit(r)),'contrast')
        r[1]['candidate']['observed']=False
        self.assertFalse(fit(r)['rules'])

    def test_frozen_forecast_and_revocation(self):
        r=[trial(i) for i in range(2)]
        old=fit(r)
        new=[trial(2,scores=(1,0)),trial(3,MOVING,action='deepen')]
        result=forecast(old,dict(swegym='deepen'),new)
        self.assertEqual(result['estimate_per_task']['score_vs_native'],-1)
        self.assertEqual(result['counts']['pairs'],2)
        self.assertFalse(fit(r+new)['rules'])
        self.assertEqual(decision(old),'contrast')
        new[0]['control']['status']='error'
        self.assertIsNone(forecast(old,dict(swegym='deepen'),new)['estimate_per_task'])
        new[0]['split']='validation'
        with self.assertRaises(ValueError):fit(new)

    def test_fallback_and_shrinking(self):
        r=[trial(i) for i in range(2)]
        self.assertEqual(decision(fit(r),MOVING),'continue')
        r[1]['candidate']['cited']=False
        r[0]['candidate']['delivered']=False
        self.assertEqual(decision(fit(r)),'continue')
