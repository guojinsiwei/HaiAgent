"""Offline patch attestation and explicit review; no live calls or GUI."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from test_main_workflow_learning import setup
from test_collaboration_learning import learning,config,FakeClient
from test_batch_input_evidence import BatchInputEvidenceTests
from python.batch_learning import learn_batch

class WorkflowProposalTests(unittest.TestCase):
    def test_patch_is_attested_from_original_raw_output_and_native_candidate_stays_inactive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);registry,state=setup(root)
            def response(data):
                learning._workflow_review_contract(data)
                return {'experiences':[],'retire_ids':[],'reason':'Synthetic patch fixture',
                    'workflow_decision':{'action':'change','reason':'Review model-call allocation'},
                    'workflow_patch':{'base_sha256':data['workflow_review_contract']['base_sha256'],
                        'upsert_nodes':[],'remove_node_ids':[],'max_model_requests':40},
                    'workflow_sources':[{'task_id':data['task']['taskId'],'snapshot_sha256':data['source_sha256'],
                        'event_indices':[0,2],'evidence_ids':[],'outcome':'unknown'}]}
            result=learning.learn_from_task(config(registry),root,FakeClient(response),state)
            self.assertEqual(result['status'],'candidate_recorded')
            self.assertFalse(result['activated'])
            self.assertTrue(result['candidate']['quarantined'])
            self.assertEqual(result['candidate']['workflow']['max_model_requests'],40)
            raw=json.loads((root/'collaboration-learning/response.txt').read_bytes())
            self.assertIn('workflow_patch',raw);self.assertNotIn('workflow',raw)
            normalized=json.loads((root/'collaboration-learning/proposal.json').read_bytes())
            self.assertIn('workflow',normalized);self.assertNotIn('workflow_patch',normalized)

    def test_batch_repair_cannot_silently_skip_review_and_stalled_auto_searches_history(self):
        fixture=BatchInputEvidenceTests();manifest,sources=fixture.batch()
        for source in sources:
            source['snapshot']['feedback'][1]['verdict']='stalled'
            # Deliberately keep effective outcome to test verdict field trigger.
            source['snapshot_sha256']=learning._hash(learning._bytes(source['snapshot']))
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);files=[];requests=[]
            for index,source in enumerate(sources):
                path=root/f'{index}.json';path.write_bytes(learning._bytes(source['snapshot']));files.append(path)
            class Client:
                testing=True
                def complete(self,role,payload):
                    requests.append(copy.deepcopy(payload))
                    result={'experiences':[],'retire_ids':[],'reason':'No supported change'}
                    if len(requests)>1:result['workflow_decision']={'action':'no_change','reason':'Current graph already replans'}
                    return json.dumps(result)
            def command(node,op,*args):
                if op=='runtime-config':return {'config':sources[0]['snapshot']['collaborationEvolution']}
                if op=='ingest':return {}
                self.fail('no_change must not record a graph candidate')
            cfg={'batch_registry':str(root/'registry'),'role_model':'offline','max_output_tokens':1000}
            with patch('python.batch_learning._command',side_effect=command),patch('python.batch_learning.retrieve_history',return_value=[]) as search:
                result=learn_batch(cfg,manifest,files,root/'learn',Client(),history_files=['historical-fixture'])
            search.assert_called_once()
            self.assertEqual(len(requests),2)
            self.assertIn('workflow_decision is required',requests[1]['messages'][0]['content'])
            self.assertEqual(result['workflow_decision']['action'],'no_change')
            self.assertEqual(result['status'],'no_candidate')
            record=json.loads((root/'learn/history-search.json').read_bytes())
            self.assertEqual(record['symptom_origins'][0]['value']['verdict'],'stalled')
            self.assertEqual(record['searched'],1)

if __name__=='__main__':unittest.main()
