"""Exact model-input reconstruction at the real learning boundary, offline."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
from additive.evolution import LearningFunction, Registry
from additive.prompting import expand_context
from test_additive_learning import configuration,trajectory,workflow_proposal


def rich_trace(task_id='train'):
    trace=trajectory(task_id);trace['official_score']=0
    plan={'hypothesis':'edit the visible sheet','steps':['select the target cell','enter the exact requested value',
          'check the visible formula','save the workbook'],
          'progress_signal':'requested cell visibly changes','abandon_when':'different workbook is open'}
    state={'app':'spreadsheet','surface':'worksheet','facts':['target cell is visible','formula bar is open'],
           'unknowns':['whether the remote save has completed']}
    trace['events']=[{'role':'solver','step':i,'input':{'task':trace['instruction'],
          'current_plan':copy.deepcopy(plan),'current_state':copy.deepcopy(state),
          'transitions':copy.deepcopy(trace['transitions'])},
          'output':{'action':{'type':'wait'}},'canonical_output':{'action':{'type':'wait'}}} for i in range(24)]
    return trace


class StructuralLearningTests(unittest.TestCase):
    def test_reconstructed_context_matches_plain_model_view_and_raw_registry(self):
        original=rich_trace();calls=[]
        class Client:
            live=False
            def complete(self,role,messages):
                calls.append(copy.deepcopy(messages))
                payload=expand_context(json.loads(messages[-1]['content']))
                self.asserted=payload['training_trajectories']['train']==original
                if not self.asserted:raise AssertionError('evidence changed before model call')
                return workflow_proposal()
        with tempfile.TemporaryDirectory() as td:
            cfg=configuration(False,True);registry=Registry(td,cfg);client=Client()
            result=LearningFunction(cfg,registry,client).learn([original])['lanes']['workflow']
            self.assertEqual(result['status'],'proposed');self.assertTrue(client.asserted)
            self.assertEqual(len(calls),1)
            self.assertIn('_value_refs',json.loads(calls[0][-1]['content']))
            self.assertEqual(registry._read()['training_trajectories']['train'],original)
            self.assertEqual(original,rich_trace())

    def test_structural_encoding_survives_retrieval_and_two_repairs_without_lost_sources(self):
        current=rich_trace('current');old=rich_trace('old');bad=workflow_proposal('old')
        bad['collaboration_experiences'][0]['sources'][0]['steps']=[999]
        replies=iter([bad,{'decision':'retrieve','task_ids':['old']},bad,workflow_proposal('old')]);calls=[]
        class Client:
            live=False
            def complete(self,role,messages):
                calls.append(copy.deepcopy(messages))
                for message in messages:
                    if message['role']=='user':expand_context(json.loads(message['content']))
                return copy.deepcopy(next(replies))
        with tempfile.TemporaryDirectory() as td:
            cfg=configuration(False,True);registry=Registry(td,cfg);registry._add_training([old])
            result=LearningFunction(cfg,registry,Client()).learn([current])['lanes']['workflow']
            self.assertEqual(result['status'],'proposed');self.assertEqual(result['format_repairs'],2)
            self.assertEqual(result['history_retrievals'],[['old']]);self.assertEqual(len(calls),4)
            supplied=[expand_context(json.loads(m['content'])) for m in calls[-1] if m['role']=='user']
            history=next(p['training_trajectories']['old'] for p in supplied if 'old' in p.get('training_trajectories',{}))
            self.assertEqual(history,old)
            self.assertEqual(supplied[-1]['accepted_source_steps'],{'current':[0,1],'old':[0,1]})
            self.assertEqual(registry._read()['training_trajectories'],{'old':old,'current':current})


if __name__=='__main__':unittest.main()
