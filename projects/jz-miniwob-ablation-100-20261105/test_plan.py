import unittest
from prepare_100 import build,TRAINING_SEEDS
from run_300 import jobs_for,ARMS
class PlanTests(unittest.TestCase):
    def test_matched_100_instances(self):
        plan=build();jobs=jobs_for(plan['tasks'])
        self.assertEqual(len(jobs),300)
        for arm in ARMS:self.assertEqual({t['id'] for t,a in jobs if a==arm},{t['id'] for t in plan['tasks']})
        self.assertTrue(all(t['seed'] not in TRAINING_SEEDS for t in plan['tasks']))
    def test_order_balanced(self):
        jobs=jobs_for(build()['tasks']);counts={a:0 for a in ARMS}
        for i in range(0,300,3):counts[jobs[i][1]]+=1
        self.assertLessEqual(max(counts.values())-min(counts.values()),1)
if __name__=='__main__':unittest.main()
