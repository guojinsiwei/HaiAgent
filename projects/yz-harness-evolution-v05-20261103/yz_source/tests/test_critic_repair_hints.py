import copy,json,unittest
from python.protocol_feedback import critic_reference_feedback


def context():
    return {'payload':{'frame_id':'F31','answer_revision':1,'proposed_answer':None,
        'evidence':{'E16':{'frame_ids':['F15','F16']},'E17':{'frame_ids':['F16','F17']},
                    'E31':{'frame_ids':['F30','F31']}},
        'visual':{'frames':[{'id':f} for f in ['F16','F17','F31','T16_0']]},
        'transient_keyframes':[{'id':'T16_0','evidence_id':'E16'}],
        'verification':{'checks':[{'id':'K1','goal_ids':['G1'],'evidence_ids':['E17']},
                                  {'id':'K2','goal_ids':['G2'],'evidence_ids':['E31']}]}}}


class CriticRepairHintTests(unittest.TestCase):
    def test_invalid_check_evidence_is_identified_without_expanding_its_scope(self):
        ctx=context();value={'task_audit':{'frame_ids':['F31']},'assessments':[{'id':'G1',
            'status':'met','basis':'historical_event','check_ids':['K1'],'evidence_ids':['E16']}]}
        before=copy.deepcopy((ctx,value));hint=critic_reference_feedback('verdict',ctx,json.dumps(value),'closure must cite executed evidence from these verification checks')
        self.assertIn('assessments[0].evidence_ids',hint)
        self.assertIn('"invalid_evidence_ids": ["E16"]',hint)
        self.assertIn('"allowed_supplied_evidence_ids": ["E17"]',hint)
        self.assertIn('"T16_0"',hint)
        self.assertEqual((ctx,value),before)

    def test_missing_current_audit_frame_does_not_forbid_historical_answer_proof(self):
        value={'task_audit':{'frame_ids':['F17']},'assessments':[]}
        hint=critic_reference_feedback('verdict',context(),json.dumps(value),'audit needs supplied current screenshot')
        self.assertIn('task_audit.frame_ids',hint)
        self.assertIn('"required_current_frame": "F31"',hint)
        self.assertIn('answer_revision=1',hint)
        self.assertIn('do not rewrite them all as current visible_result',hint)
        self.assertIn('evidence_type=answer',hint)

    def test_goal_coverage_does_not_acquire_extra_evidence_requirements(self):
        value={'task_audit':{'frame_ids':['F31']},'assessments':[{'id':'G0','status':'met',
            'basis':'goal_coverage','evidence_ids':[]}]}
        hint=critic_reference_feedback('verdict',context(),json.dumps(value),'other error')
        self.assertIn('"diagnostics": []',hint)

    def test_foreign_goal_checks_do_not_supply_allowed_evidence(self):
        value={'assessments':[{'id':'G1','status':'met','check_ids':['K2'],'evidence_ids':['E31']}]}
        hint=critic_reference_feedback('verdict',context(),json.dumps(value),'wrong goal check')
        self.assertIn('"invalid_evidence_ids": ["E31"]',hint)
        self.assertIn('"allowed_supplied_evidence_ids": []',hint)

    def test_invalid_json_returns_catalogue_without_fabricated_assessments(self):
        hint=critic_reference_feedback('verdict',context(),'not json','JSON parse error')
        self.assertIn('JSON parse error',hint)
        self.assertIn('"check_id": "K1"',hint)
        self.assertIn('status=unknown',hint)

    def test_malformed_reference_types_do_not_break_the_error_handler(self):
        value={'task_audit':{'frame_ids':None},'assessments':[{'id':'G1','status':'met',
            'check_ids':[{}],'evidence_ids':None}]}
        hint=critic_reference_feedback('verdict',context(),json.dumps(value),'malformed references')
        self.assertIn('"required_current_frame": "F31"',hint)
        self.assertIn('"allowed_supplied_evidence_ids": []',hint)

    def test_real_agent_dispatch_uses_new_hint_for_verdict_and_reliable_review(self):
        from python.suz_agent import repair_feedback
        for stage in ['verdict','review']:
            hint=repair_feedback('critic',stage,context(),'{}','invalid proof')
            self.assertIn('Exact supplied check/reference catalogue',hint)
            self.assertNotIn('basis must equal visible_result',hint)


if __name__=='__main__':unittest.main()
