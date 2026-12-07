"""Offline contracts for development-pool reuse; no model or GUI is invoked."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
TEMP=ROOT/'.test-tmp';TEMP.mkdir(exist_ok=True)
sys.path[:0]=[str(ROOT/'yz_source'),str(ROOT/'ablation/online')]
import run as online


class CoveragePoolTests(unittest.TestCase):
    def test_previous_normal_failure_sources_cover_new_candidate_without_new_episodes(self):
        self.exercise(stale=False)

    def test_stale_sources_rejected_and_fresh_collection_stays_within_checkpoint_bound(self):
        self.exercise(stale=True)

    def test_training_and_task_validation_sources_cannot_enter_local_pool(self):
        for excluded in ('training','task_validation'):
            with self.subTest(excluded=excluded):self.exercise(stale=False,excluded=excluded)

    def exercise(self,stale,excluded=None):
        with tempfile.TemporaryDirectory(dir=TEMP) as directory:
            root=Path(directory);arm='full'
            parent={'id':'parent','policy_id':'same','experiences':[],'workflow':{'hook':'agent_main'}}
            config={'version_id':'same','experiences':[],'workflow':parent['workflow']}
            current={'registry_version_id':'parent','config':config}
            candidate={**parent,'id':'candidate','parent':'parent','training_tasks':['train']}
            def job(name):return {'id':name,'name':name,'seed':1,'split':'development'}
            previous={'after_episode':10,'local_sources':[job('normal'),job('failure')],
                'task_validation':[job('old-validation')]}
            checkpoint={'after_episode':20,'local_sources':[job('new1'),job('new2'),job('new3')],
                'task_validation':[job('validation')]}
            if excluded=='training':candidate['training_tasks'].append('normal')
            if excluded=='task_validation':previous['task_validation'].append(job('normal'))
            manifest={'tasks':[{'id':'train'}],'checkpoints':[previous,checkpoint]}
            plan={'runtime_sha256':'runtime','node':'node'}
            def seal(out,item,cfg):
                (out/'main-workflow-traces/F1').mkdir(parents=True)
                online.save(out.with_suffix('.task.json'),item)
                online.save(out/'run-config.json',{'task_id':item['id'],'online_ablation_arm':arm,
                    'collaboration_source_sha256':'runtime','collaboration_evolution':cfg})
                online.save(out/'batch-source.json',{'taskId':item['id'],'halted':'done','collaborationEvolution':cfg})
                online.save(out/'result.json',{'official_score':1})
            old_config={**config,'version_id':'old'} if stale else config
            for i,item in enumerate(previous['local_sources']):
                seal(root/'arms/full/updates/10'/f'local-source-{i}',item,old_config)
            work=root/'arms/full/updates/20';work.mkdir(parents=True)
            def episode(root,plan,arm,item,current,out):seal(out,item,current['config'])
            def freeze(out,frame,destination):destination.mkdir()
            def sample(request,out):
                return {'eligible':True,'kind':'failure' if request['case']['task_id']=='failure' else 'normal',
                    'expect':{'checks':[{'path':'state.test','equals':True}]}}
            def probe(request,out):
                return {'stopped_on_input_change':request['case']['task_id']=='failure'}
            with patch.object(online,'cli',return_value={'versions':{'parent':parent}}),\
                 patch.object(online,'base_config',return_value={}),\
                 patch.object(online,'episode',side_effect=episode) as live,\
                 patch('python.main_workflow_trace.freeze_main_trace',side_effect=freeze),\
                 patch('baseline_sampling.sample_baseline',side_effect=sample),\
                 patch('python.main_workflow_evaluation.main_preflight',side_effect=probe) as free:
                suite=online.prepare_suite(root,plan,arm,checkpoint,current,candidate,work,manifest)
            diagnostic=online.read(work/'coverage-sampling.json')
            if stale:
                self.assertIsNone(suite)
                self.assertEqual(live.call_count,3)
                self.assertEqual(diagnostic['reused_cases'],0)
                self.assertEqual(len(diagnostic['rejected_sources']),2)
                self.assertEqual(diagnostic['new_development_episodes'],3)
                self.assertEqual(free.call_count,3)
            elif excluded:
                self.assertEqual(live.call_count,1)
                self.assertEqual({row['task_id'] for row in suite['local_cases']},{'failure','new1'})
                self.assertEqual(len(diagnostic['rejected_sources']),1)
                self.assertIn('overlaps training or task-validation',diagnostic['rejected_sources'][0]['reason'])
            else:
                live.assert_not_called()
                self.assertEqual(free.call_count,2)
                self.assertEqual({row['kind'] for row in suite['local_cases']},{'normal','failure'})
                self.assertEqual({row['task_id'] for row in suite['local_cases']},{'normal','failure'})
                self.assertEqual(diagnostic['reused_cases'],2)
                self.assertEqual(diagnostic['exposed_cases'],1)
                self.assertEqual(diagnostic['new_development_episodes'],0)
                self.assertEqual(suite['task_cases'][0]['task_id'],'validation')


if __name__=='__main__':unittest.main()
