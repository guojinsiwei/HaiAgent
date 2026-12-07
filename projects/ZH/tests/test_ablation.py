import importlib.util,json,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def module(name):
    spec=importlib.util.spec_from_file_location(name,ROOT/'ablation'/(name+'.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
runner=module('run');report=module('summarize')
class AblationTests(unittest.TestCase):
    def test_pairing_order_and_leakage(self):
        manifest={'tasks':[{'id':'t','split':'train'},{'id':'a','split':'validation'},{'id':'b','split':'validation'}]}
        plan={'arms':['full','without_local','without_task','without_collaboration']}
        jobs=runner.plan_jobs(plan,manifest,{'t'})
        self.assertEqual(len(jobs),8);self.assertEqual(jobs[4][1],'without_local')
        with self.assertRaisesRegex(ValueError,'leaked'):runner.plan_jobs(plan,manifest,{'a'})
    def test_missing_episode_never_becomes_zero_score(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp);(r/'experiment.json').write_text(json.dumps({'tasks':['a','b'],'plan':{'arms':['full','without_task'],'collaboration_effect_available':False}}))
            d=r/'a/full';d.mkdir(parents=True);(d/'result.json').write_text(json.dumps({'official_score':1,'total_accounted_cny':.1,'model_requests':2}))
            result=report.summarize(r)
            self.assertEqual(len(result['tasks']),2);self.assertEqual(result['complete_pairs'],0);self.assertEqual(result['means'],{})
            d=r/'a/without_task';d.mkdir();(d/'result.json').write_text(json.dumps({'official_score':0,'total_accounted_cny':.2,'model_requests':4}))
            result=report.summarize(r);self.assertEqual(result['complete_pairs'],1);self.assertEqual(result['means']['full']['official_score'],1)
if __name__=='__main__':unittest.main()
