"""Original-source history packing; no model or GUI calls."""
import copy
import tempfile
import unittest
from pathlib import Path

import test_batch_input_evidence as fixtures
from python.batch_learning import build_batch_input, load_historical_sources, attach_history
from python.collaboration_learning import _bytes, _hash


class CrossBatchHistoryTests(unittest.TestCase):
    def fixture(self):
        fixture=fixtures.BatchInputEvidenceTests()
        manifest,current=fixture.batch()
        old=fixture.snapshot('previous-batch')
        old['collaborationEvolution']['version_id']='older-version'
        source={'task_id':old['taskId'],'snapshot':old,'snapshot_sha256':_hash(_bytes(old))}
        manifest['tasks'].append({'id':old['taskId'],'split':'train','domain':'0'})
        context={'schema_version':1,'active_version_id':'base','active_config_id':'same',
            'hypotheses':[{'status':'unvalidated_hypothesis','candidate_version_id':'old-candidate',
                'proposal_id':'old-proposal','experience':{'id':'same-lesson','kind':'collaboration',
                    'lesson':'Inspect the repeated handoff gap','sources':[{
                        'task_id':old['taskId'],'snapshot_sha256':source['snapshot_sha256'],
                        'event_indices':[0,1,5,6],'evidence_ids':['E3'],'outcome':'effective'}]}}]}
        return manifest,current,context,source

    def test_original_history_can_supply_citations_under_an_older_graph(self):
        manifest,current,context,source=self.fixture()
        before=copy.deepcopy(source)
        data=build_batch_input(manifest,current,learning_context=context,historical_sources=[source])
        history=data['historical_trajectories'][0]
        self.assertEqual(source,before)
        self.assertEqual(data['source_sha256'],current[0]['snapshot_sha256'])
        self.assertEqual(history['source_sha256'],source['snapshot_sha256'])
        self.assertTrue({0,1,5,6} <= {r['index'] for r in history['events']})
        self.assertEqual(history['outcome_support'][0]['allowed_outcomes'],['unknown','effective'])
        self.assertNotIn('min_workflow_support_tasks',data['batch_policy'])

    def test_holdout_missing_original_and_tampered_history_are_rejected(self):
        for case in ('heldout','missing','tampered'):
            with self.subTest(case=case):
                manifest,current,context,source=self.fixture()
                history=[source]
                if case=='heldout':manifest['tasks'][-1]['split']='validation'
                if case=='missing':history=[]
                if case=='tampered':source['snapshot']['events'][1]['step']=999
                with self.assertRaises(ValueError):
                    build_batch_input(manifest,current,learning_context=context,historical_sources=history)

    def test_context_budget_omits_whole_notes_without_destroying_the_pool(self):
        manifest,current,context,source=self.fixture()
        context['hypotheses'][0]['experience']['lesson']='x'*10000
        before=copy.deepcopy(context)
        data=build_batch_input(manifest,current)
        cap=len(_bytes(data).decode('utf-8'))+2500
        attach_history(data,manifest,context,[source],max_chars=cap)
        self.assertEqual(context,before)
        self.assertEqual(data['learning_context']['hypotheses'],[])
        self.assertEqual(data['historical_trajectories'],[])
        self.assertEqual(data['history_coverage']['hypotheses_omitted'],1)
        self.assertLessEqual(len(_bytes(data).decode('utf-8')),cap)

    def test_loader_verifies_original_bytes_and_training_split_before_any_call(self):
        manifest,current,context,source=self.fixture()
        tmp_root=Path(__file__).resolve().parents[1]/'.test-tmp'
        tmp_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=tmp_root) as tmp:
            registry=Path(tmp);(registry/'sources').mkdir()
            path=registry/'sources'/f"{source['snapshot_sha256']}.json"
            path.write_bytes(_bytes(source['snapshot']))
            self.assertEqual(load_historical_sources(registry,manifest,context,current),[source])
            path.write_bytes(path.read_bytes()+b' ')
            with self.assertRaisesRegex(ValueError,'hash/task'):
                load_historical_sources(registry,manifest,context,current)
            manifest['tasks'][-1]['split']='validation'
            with self.assertRaisesRegex(ValueError,'not training'):
                load_historical_sources(registry,manifest,context,current)


if __name__=='__main__':unittest.main()
