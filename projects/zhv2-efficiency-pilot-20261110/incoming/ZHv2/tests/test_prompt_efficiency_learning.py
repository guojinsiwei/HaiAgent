"""Offline prompt packing and bounded repair regression tests."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from additive import prompting
from additive.evolution import LearningFunction, Registry
from test_additive_learning import configuration, trajectory, workflow_proposal


class PackingTests(unittest.TestCase):
    def payload(self):
        text = 'Keep the exact Unicode target: 中文文件名.xlsx; quotes " and newline\n' * 20
        trace = trajectory()
        trace['instruction'] = text
        trace['official_score'] = 0
        trace['events'] = [{'role': 'solver', 'input': {'task': text, 'transitions': trace['transitions']},
                            'output': {'action': {'type': 'wait'}}, 'canonical_output': {'action': {'type': 'wait'}}}
                           for _ in range(12)]
        return {'new_task_ids': ['train'], 'training_trajectories': {'train': trace},
                'accepted_source_steps': {'train': [0, 1]}}

    def test_roundtrip_preserves_full_evidence_and_never_mutates_raw(self):
        raw = self.payload(); before = copy.deepcopy(raw)
        packed = prompting.pack_context(raw)
        self.assertIn('_text_refs', packed)
        self.assertEqual(prompting.expand_context(packed), raw)
        self.assertEqual(raw, before)
        self.assertEqual(packed['new_task_ids'], ['train'])
        self.assertEqual(packed['accepted_source_steps'], {'train': [0, 1]})
        self.assertLess(len(json.dumps(packed).encode()), len(json.dumps(raw).encode()) * .4)

    def test_small_payloads_and_reserved_keys_are_not_encoded(self):
        for value in ({'instruction': 'short'}, {'value': {'$text_ref': 'literal'}},
                      {'_text_refs': 'belongs to user'}, {'_context_encoding': 'belongs to user'}):
            self.assertEqual(prompting.pack_context(value), value)

    def test_no_truncation_or_merging_distinct_text(self):
        value=self.payload()
        value['different'] = [{'instruction': 'A' * 400}, {'instruction': 'B' * 400}]
        self.assertEqual(prompting.expand_context(prompting.pack_context(value)), value)

    def test_messages_include_reference_rule_only_when_net_smaller(self):
        messages=[{'role':'system','content':'Original safety and evidence contract.'},
                  {'role':'user','content':json.dumps(self.payload(),ensure_ascii=False)}]
        packed,_=prompting.prepare_messages(messages)
        self.assertIn(prompting.REFERENCE_RULE, packed[0]['content'])
        self.assertEqual(prompting.expand_context(json.loads(packed[1]['content'])), self.payload())
        self.assertEqual(messages[0]['content'], 'Original safety and evidence contract.')
        small=[{'role':'system','content':'Original'}, {'role':'user','content':'{"instruction":"short"}'}]
        self.assertEqual(prompting.prepare_messages(small)[0],small)

    def test_long_source_identifiers_are_kept_literal_even_if_repeated(self):
        payload=self.payload();task_id='source-task-'+('identifier-'*20)
        payload['new_task_ids']=[task_id]*4
        payload['source']={'task_id':task_id,'version_id':task_id,'sha256':task_id}
        packed=prompting.pack_context(payload)
        self.assertEqual(packed['new_task_ids'],[task_id]*4)
        self.assertEqual(packed['source'],payload['source'])
        self.assertEqual(prompting.expand_context(packed),payload)


class LearningRepairTests(unittest.TestCase):
    def test_only_latest_format_error_is_resent_but_every_error_is_audited(self):
        class Client:
            live=False
            def __init__(self):self.calls=[]
            def complete(self,role,messages):
                self.calls.append(copy.deepcopy(messages))
                i=len(self.calls)
                return {'decision':'propose','collaboration_experiences':[], 'reason':'invalid-revision-'+str(i)}
        with tempfile.TemporaryDirectory() as temp:
            cfg=configuration(False,True);registry=Registry(Path(temp)/'registry',cfg);client=Client()
            result=LearningFunction(cfg,registry,client).learn([trajectory()])
            self.assertEqual(result['lanes']['workflow']['status'],'repair_pending')
            self.assertEqual(len(client.calls),5)
            self.assertEqual(sum(m['role']=='assistant' for m in client.calls[-1]),1)
            self.assertIn('invalid-revision-4',str(client.calls[-1]))
            self.assertNotIn('invalid-revision-1',str(client.calls[-1]))
            errors=[h for h in registry._read()['history'] if h['event']=='proposal_format_error']
            self.assertEqual(len(errors),5)

    def test_learner_packs_large_inputs_but_registry_keeps_originals(self):
        raw=PackingTests().payload()['training_trajectories']['train']
        class Client:
            live=False
            def __init__(self):self.calls=[]
            def complete(self,role,messages):
                self.calls.append(copy.deepcopy(messages));return {'decision':'no_change','reason':'offline test'}
        with tempfile.TemporaryDirectory() as temp:
            cfg=configuration(False,True);registry=Registry(Path(temp)/'registry',cfg);client=Client()
            LearningFunction(cfg,registry,client).learn([raw])
            payload=json.loads(client.calls[0][1]['content'])
            self.assertIn('_text_refs',payload)
            self.assertEqual(prompting.expand_context(payload)['training_trajectories']['train'],raw)
            self.assertEqual(registry._read()['training_trajectories']['train'],raw)

    def test_context_packing_can_be_disabled_for_model_ab_comparison(self):
        class Client:
            live=False
            def __init__(self):self.calls=[]
            def complete(self,role,messages):
                self.calls.append(copy.deepcopy(messages));return {'decision':'no_change','reason':'offline test'}
        with tempfile.TemporaryDirectory() as temp:
            cfg=configuration(False,True);registry=Registry(Path(temp)/'registry',cfg);client=Client()
            LearningFunction(cfg,registry,client,compact_context=False).learn([
                PackingTests().payload()['training_trajectories']['train']])
            self.assertNotIn('_text_refs',json.loads(client.calls[0][1]['content']))


if __name__=='__main__':unittest.main()
