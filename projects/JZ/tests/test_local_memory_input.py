import copy
import sys
from pathlib import Path
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'yz_source'))
from python.structured_input import project_solver_input


class LocalMemoryInputTests(unittest.TestCase):
    def test_unstructured_solver_cannot_reintroduce_old_assistant_lessons(self):
        request={'messages':[{'role':'system','content':'native rules'},
            {'role':'assistant','content':'OLD_LESSON from thought history'},
            {'role':'user','content':[{'type':'image_url','image_url':{'url':'current pixels'}},
                                      {'type':'text','text':'current instruction'}]}]}
        saved=copy.deepcopy(request)
        guidance={'payload':{'evidence':{'E1':{'command':'pyautogui.click(1,2)'}},'memory':[]}}
        projected,stats=project_solver_input(request,guidance,False,task_memory_enabled=False)
        self.assertEqual(projected['messages'],[request['messages'][0],request['messages'][-1]])
        self.assertEqual(request,saved)
        self.assertFalse(stats['task_memory_enabled'])
        self.assertEqual(guidance['payload']['evidence']['E1']['command'],'pyautogui.click(1,2)')
        full,_=project_solver_input(request,None,False)
        self.assertEqual(full,request)

    def test_disabled_history_requires_controller_raw_context(self):
        with self.assertRaisesRegex(ValueError,'raw controller evidence'):
            project_solver_input({},None,False,task_memory_enabled=False)


if __name__=='__main__':unittest.main()
