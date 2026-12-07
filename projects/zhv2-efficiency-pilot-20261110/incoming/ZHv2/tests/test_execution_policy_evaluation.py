"""No models: exact request boundary checks for executable policy interventions."""
import copy
import json
import sys
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'yz_source'))
from python import evaluation_runner as runner

def packet(data):
    return {'model':'fixed','temperature':0,'messages':[{'role':'system','content':'native'},
        {'role':'user','content':[{'type':'text','text':json.dumps(data)},
        {'type':'image_url','image_url':{'url':'data:image/png;base64,FROZEN'}}]}]}

class PolicyEquivalence(unittest.TestCase):
    def setUp(self):
        self.memories=[{'id':'M1','condition':'old route','evidence_ids':['E1']},
                       {'id':'M2','condition':'current route','evidence_ids':['E2']}]
        rows=[{'text':'older claim','evidence_ids':['E1']},{'text':'pending conflict','evidence_ids':['E2']}]
        self.data={'task_id':'heldout','original_task':'Inspect saved result','planner':{'unchanged':True},
          'evidence':{'E1':{'id':'E1','complete':True}},'memory':self.memories,
          'memory_budget':{'reserved_chars':8000,'used_chars':len(json.dumps(self.memories,separators=(',',':'))),
                           'omitted_ids':[],'whole_records':True},
          'structured_context':{'facts':rows,'unresolved_issues':[],'incomplete_plans':[],
                                'analysis_and_conclusions':[],'archive_counts':{'facts':2}},
          'feedback':[{'reason':'unaltered'}]}
        self.original=packet(self.data)
        self.sources={'memory':self.memories,'evidence':{'E1':{'id':'E1','complete':True},'E2':{'id':'E2','complete':True}}}
    def check(self,data,original=None,native=None):
        return runner.check_policy_request_equivalence(original or self.original,packet(data),native or self.original,
                                                       '\nCOLLAB_RULES',self.sources,'planner')
    def test_whole_record_reorder_and_archive_evidence_allowed(self):
        changed=copy.deepcopy(self.data);changed['memory'].reverse();changed['structured_context']['facts'].reverse()
        changed['evidence']['E2']=self.sources['evidence']['E2']
        self.assertTrue(self.check(changed)['whole_record_sources_verified'])
    def test_allowed_fields_cannot_hide_record_fabrication_or_loss(self):
        for field in ['memory','structured','evidence','metadata','recall_set','budget']:
            changed=copy.deepcopy(self.data)
            if field=='memory':changed['memory'][0]['condition']='invented current applicability'
            if field=='structured':changed['structured_context']['facts'][0]['text']='invented fact'
            if field=='evidence':changed['evidence']['E1']['complete']=False
            if field=='metadata':changed['structured_context']['archive_counts']['facts']=999
            if field=='recall_set':changed['memory_budget']['omitted_ids']=['M3']
            if field=='budget':changed['memory_budget']['reserved_chars']=9000
            with self.subTest(field=field),self.assertRaises(ValueError):self.check(changed)
    def test_task_feedback_images_and_model_remain_identical(self):
        for field in ['original_task','feedback','planner']:
            changed=copy.deepcopy(self.data);changed[field]='tampered'
            with self.subTest(field=field),self.assertRaises(ValueError):self.check(changed)
        for kind in ['model','image']:
            current=copy.deepcopy(self.original)
            if kind=='model':current['model']='changed'
            else:current['messages'][1]['content'][1]['image_url']['url']='new-image'
            with self.subTest(kind=kind),self.assertRaises(ValueError):
                runner.check_policy_request_equivalence(self.original,current,self.original,'\nCOLLAB_RULES',self.sources,'planner')
    def test_archived_policy_cannot_be_replaced_by_different_native_reference(self):
        changed=copy.deepcopy(self.data);changed['memory'].reverse()
        with self.assertRaisesRegex(ValueError,'archived policy request mismatch'):
            self.check(self.data,native=packet(changed))
    def test_monitor_cannot_change_planner_memory_fields(self):
        changed=copy.deepcopy(self.data);changed['memory'].reverse()
        with self.assertRaisesRegex(ValueError,'non-intervention'):
            runner.check_policy_request_equivalence(self.original,packet(changed),self.original,'\nCOLLAB_RULES',self.sources,'monitor')

if __name__=='__main__':unittest.main()
