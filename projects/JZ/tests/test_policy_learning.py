"""Offline executable-policy learning contract; fake model replies, no external calls."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from test_collaboration_learning import learning, snapshot, config, FakeClient, RecordingRunner


def policy():
    return {'schema_version':1,'rules':[{'id':'prefer-route-memory','target':'memory',
        'when':{'field':'context.role','op':'eq','value':'solver'},
        'select':{'field':'record.same_route','op':'eq','value':True},'effect':{'priority':4}}]}


def candidate(data):
    return {'experiences':[],'retire_ids':[],'reason':'Observed missing route-relevant context in a synthetic fixture',
            'execution_policy':policy(),'policy_sources':[{'task_id':data['task']['taskId'],
                'snapshot_sha256':data['source_sha256'],'evidence_ids':[],'event_indices':[0],'outcome':'unknown'}]}


class PolicyLearningTests(unittest.TestCase):
    def test_policy_only_fake_model_reply_reaches_real_store_as_quarantined_candidate(self):
        with tempfile.TemporaryDirectory() as folder:
            directory=Path(folder);registry=directory/'registry'
            subprocess.run(['node',str(learning.ROOT/'cli.mjs'),'init','--registry',str(registry)],capture_output=True,check=True)
            client=FakeClient(candidate)
            result=learning.learn_from_task(config(registry),directory,client,snapshot())
            self.assertEqual(result['status'],'candidate_recorded')
            self.assertFalse(result['activated']);self.assertEqual(len(client.requests),1)
            version=result['candidate'];self.assertTrue(version['quarantined']);self.assertEqual(version['execution_policy'],policy())
            self.assertEqual(version['experiences'],[])
            store=json.loads((registry/'experience-store.json').read_bytes());self.assertNotEqual(store['active'],version['id'])
            source=json.loads((directory/'collaboration-learning/input.json').read_bytes())
            self.assertIsNone(source['existing_execution_policy'])
            self.assertIn('rules are executed',client.requests[0][1]['messages'][0]['content'])

    def test_input_exposes_pinned_policy_for_replacement_and_clear(self):
        state=snapshot();state['collaborationEvolution']={'execution_policy':policy(),'experiences':[]}
        data=learning.build_learning_input(state,'0'*64,[],64000)
        self.assertEqual(data['existing_execution_policy'],policy())
        data['existing_execution_policy']['rules'].clear();self.assertEqual(len(state['collaborationEvolution']['execution_policy']['rules']),1)

    def test_unseen_source_and_unsupported_operation_are_repaired_once_then_rejected(self):
        for defect in ['source','operation']:
            with self.subTest(defect=defect),tempfile.TemporaryDirectory() as folder:
                directory=Path(folder);runner=RecordingRunner()
                def bad(data):
                    value=candidate(data)
                    if defect=='source':value['policy_sources'][0]['event_indices']=[999]
                    else:value['execution_policy']['rules'][0]['effect']['execute']='arbitrary command'
                    return value
                client=FakeClient(bad)
                with self.assertRaises(learning.LearningProtocolError):learning.learn_from_task(config(directory),directory,client,snapshot(),runner=runner)
                self.assertEqual(len(client.requests),2)
                self.assertNotIn('propose',[row[2] for row in runner.commands])

    def test_policy_fields_are_paired_and_extra_fields_rejected(self):
        data=learning.build_learning_input(snapshot(),'0'*64,[],64000)
        value=candidate(data);del value['policy_sources']
        with self.assertRaises(ValueError):learning._parse_output(json.dumps(value))
        value=candidate(data);value['extra']=True
        with self.assertRaises(ValueError):learning._parse_output(json.dumps(value))


if __name__=='__main__':unittest.main()
