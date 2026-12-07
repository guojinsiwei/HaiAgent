import copy,json,unittest
from python.answer_artifact import proposed_answer,answer_protocol_hint,solver_protocol_feedback,UNIT_POLICY,TASK_TYPES,STATUSES
from python.protocol_feedback import reference_feedback


class ProtocolUnitsTests(unittest.TestCase):
    def test_units_are_preserved_in_nested_deliverables_without_coercing_numbers(self):
        values=[{'width':'16 inches','height':'24 inches','weight':'1.20 kg'},
                {'width':16,'height':24},'25%','$10.99',{'value':0,'unit':None}]
        raw='FINAL_ANSWER_JSON: '+json.dumps(dict(task_type='RETRIEVE',status='SUCCESS',retrieved_data=values))
        self.assertEqual(proposed_answer(raw)['retrieved_data'],values)

    def test_no_automatic_unit_inference_or_new_fields(self):
        value={'task_type':'RETRIEVE','status':'SUCCESS','retrieved_data':[{'width':16,'height':24}]}
        self.assertEqual(proposed_answer('FINAL_ANSWER_JSON: '+json.dumps(value)),value)
        self.assertIn('explicitly requires numeric fields',UNIT_POLICY)
        self.assertIn('Never guess a unit',UNIT_POLICY)

    def test_schema_guidance_matches_every_parser_enum(self):
        hint=answer_protocol_hint()
        for kind in TASK_TYPES:
            self.assertIn(kind,hint)
            for status in STATUSES:
                value=dict(task_type=kind,status=status,retrieved_data=['observed 3 cm'] if kind=='RETRIEVE' else None)
                self.assertEqual(proposed_answer('FINAL_ANSWER_JSON: '+json.dumps(value)),value)
        for status in STATUSES:self.assertIn(status,hint)
        for kind in ['answer','openqa','retrieve','EXECUTE']:
            with self.assertRaisesRegex(ValueError,'allowed='):
                proposed_answer('FINAL_ANSWER_JSON: '+json.dumps(dict(task_type=kind,status='SUCCESS',retrieved_data=[])))
        self.assertIn('OUTSIDE the python code block',hint)
        self.assertIn('ONLY the status argument',hint)

    def test_pause_repair_does_not_relax_execution_permissions(self):
        from python.gui_normalize import normalize_code
        code="pyautogui.PAUSE = 0.5\npyautogui.click(10, 20)"
        with self.assertRaisesRegex(ValueError,'Only local GUI literal'):normalize_code(code)
        hint=solver_protocol_feedback('Only local GUI literal assignments available',True)
        self.assertIn('pyautogui.PAUSE = 0.5 are unsupported',hint)
        self.assertIn('explicit bounded pyautogui.sleep',hint)
        self.assertIn('retrieved_data',hint)
        for code in ['import os\nos.system("whoami")','pyautogui.click(foo(),20)']:
            with self.assertRaises(ValueError):normalize_code(code)

    def test_reference_feedback_reports_nested_paths_without_mutation(self):
        payload={'evidence':{'E2':{}},'visual':{'frames':[{'id':'F2'}]},'memory':[{'id':'M1'}]}
        value={'diagnosis':{'alternatives':[{'evidence_ids':['E999']}]},'memories':[{'evidence_ids':None}]}
        before=copy.deepcopy((payload,value))
        hint=reference_feedback(payload,json.dumps(value))
        self.assertIn('$.diagnosis.alternatives[0].evidence_ids',hint)
        self.assertIn('$.memories[0].evidence_ids',hint)
        for ref in ['E2','E999','F2','M1']:self.assertIn(ref,hint)
        self.assertEqual((payload,value),before)
        self.assertIn('not an executed transition',hint)

    def test_invalid_json_has_catalogue_without_a_fabricated_proposal(self):
        hint=reference_feedback({'evidence':{'E3':{}}},'not json')
        self.assertIn('E3',hint)
        self.assertIn('"proposed_reference_fields": []',hint)


if __name__=='__main__':unittest.main()
