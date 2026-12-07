"""Lossless prompt compression and bounded repairs, using offline clients only."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from additive import prompting
from additive.evolution import LearningFunction, Registry
from test_additive_learning import configuration, trajectory, workflow_proposal
from test_zh_learning import SequenceClient


class PromptPackingTests(unittest.TestCase):
    def test_lossless_nested_multilingual_context_and_no_input_mutation(self):
        repeated = '请保留文件名、公式和GUI目标。\n' * 45
        payload = {'task':repeated, 'events':[{'input':{'task':repeated},
            'output':{'text':repeated}, 'canonical_output':{'different':True}} for _ in range(10)],
            'official_score':None,'accepted_source_steps':[0,1,8],'flags':[False,0,'']}
        before=copy.deepcopy(payload)
        packed=prompting.pack_context(payload)
        self.assertEqual(prompting.expand_context(packed),before)
        self.assertEqual(payload,before)
        self.assertLess(len(json.dumps(packed).encode()),len(json.dumps(payload).encode())//2)

    def test_small_payload_and_reserved_markers_are_unchanged(self):
        for payload in ({'task':'short'}, {'_text_refs':{'user':'data'},'task':'x'*500},
                        {'events':[{'$text_ref':'literal user object'}],'task':'x'*500}):
            self.assertEqual(prompting.pack_context(payload),payload)

    def test_decoder_rejects_unknown_refs_and_nonstring_definitions(self):
        for table,ref in ({'t1':'text'},'t2'),({'t1':{'$text_ref':'t1'}},'t1'):
            with self.assertRaises(ValueError):
                prompting.expand_context({'_context_encoding':'text_refs_v1','_text_refs':table,
                                          'task':{'$text_ref':ref}})

    def test_wire_rules_only_appear_if_total_request_is_smaller(self):
        small=[{'role':'system','content':'rules'},{'role':'user','content':'{"task":"small"}'}]
        wire,stats=prompting.prepare_messages(small)
        self.assertEqual(wire,small);self.assertFalse(stats['changed'])
        long='identical context with exact coordinates (142, 900) and filename output.xlsx '*100
        payload={'events':[{'input':{'task':long}} for _ in range(12)]}
        messages=[{'role':'system','content':'safety rules'}, {'role':'user','content':json.dumps(payload)}]
        wire,stats=prompting.prepare_messages(messages)
        self.assertTrue(stats['changed']);self.assertLess(stats['after_text_bytes'],stats['before_text_bytes'])
        self.assertIn('$text_ref',wire[0]['content'])
        self.assertEqual(prompting.expand_context(json.loads(wire[1]['content'])),payload)
        self.assertEqual(messages[0]['content'],'safety rules')


class LearningPromptTests(unittest.TestCase):
    def test_learning_compacts_wire_but_preserves_registry_raw_trajectory(self):
        with tempfile.TemporaryDirectory() as td:
            cfg=configuration(False,True);registry=Registry(td,cfg)
            client=SequenceClient([workflow_proposal()]);learner=LearningFunction(cfg,registry,client)
            tr=trajectory();tr['instruction']='visible form and target filename '*150
            tr['events']=[{'role':'solver','step':i,'input':{'task':tr['instruction']},
                           'output':{'action':{'type':'wait'}},'canonical_output':{'action':{'type':'wait'}}} for i in range(12)]
            original=copy.deepcopy(tr)
            result=learner.learn([tr])
            self.assertEqual(result['lanes']['workflow']['status'],'proposed')
            payload=prompting.expand_context(json.loads(client.calls[0][1][-1]['content']))
            self.assertEqual(payload['training_trajectories']['train'],original)
            self.assertEqual(registry._read()['training_trajectories']['train'],original)
            self.assertEqual(tr,original)
            self.assertEqual(len(client.calls),1)

    def test_many_repairs_keep_latest_error_pair_and_all_retrieval_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            cfg=configuration(False,True);registry=Registry(td,cfg)
            client=SequenceClient([{'decision':'propose','collaboration_experiences':[]}]*4+[workflow_proposal()])
            result=LearningFunction(cfg,registry,client).learn([trajectory()])['lanes']['workflow']
            self.assertEqual(result['status'],'proposed');self.assertEqual(result['format_repairs'],4)
            self.assertEqual(len(client.calls),5)
            for _,messages in client.calls[1:]:
                self.assertEqual(sum(m['role']=='assistant' for m in messages),1)
                self.assertEqual(json.loads(messages[-1]['content'])['accepted_source_steps'],{'train':[0,1]})
            errors=[e for e in registry._read()['history'] if e['event']=='proposal_format_error']
            self.assertEqual(len(errors),4)

    def test_compression_can_be_disabled_for_comparison(self):
        with tempfile.TemporaryDirectory() as td:
            cfg=configuration(False,True);registry=Registry(td,cfg)
            client=SequenceClient([workflow_proposal()])
            LearningFunction(cfg,registry,client,compact_context=False).learn([trajectory()])
            self.assertNotIn('_context_encoding',json.loads(client.calls[0][1][1]['content']))

    def test_retrieval_between_repairs_keeps_source_and_exact_canonical_outputs(self):
        with tempfile.TemporaryDirectory() as td:
            cfg=configuration(False,True);registry=Registry(td,cfg)
            old=trajectory('old');old['events']=[{'output':{'a':'raw'},'canonical_output':{'a':'normalized'}}]
            registry._add_training([old])
            bad=workflow_proposal('old');bad['collaboration_experiences'][0]['sources'][0]['steps']=[99]
            client=SequenceClient([bad,{'decision':'retrieve','task_ids':['old']},bad,workflow_proposal('old')])
            result=LearningFunction(cfg,registry,client).learn([trajectory('current')])['lanes']['workflow']
            self.assertEqual(result['status'],'proposed')
            self.assertEqual(result['history_retrievals'],[['old']])
            self.assertEqual(result['format_repairs'],2)
            final=client.calls[-1][1]
            payloads=[prompting.expand_context(json.loads(m['content'])) for m in final if m['role']=='user']
            retrieved=[p for p in payloads if 'old' in p.get('training_trajectories',{})]
            self.assertEqual(retrieved[0]['training_trajectories']['old'],old)
            self.assertEqual(payloads[-1]['accepted_source_steps'],{'current':[0,1],'old':[0,1]})
            self.assertEqual(len(client.calls),4)


if __name__=='__main__':unittest.main()
