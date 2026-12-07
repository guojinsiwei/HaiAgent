import io
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from additive.webarena_lite import WebArenaLiteEnvironment
from additive.config import make_config
from additive.agent import MinimalGUIAgent
from additive.runner import run_episode
from test_additive_agent import FakeClient,task,workspace_temp


class LiteTests(unittest.TestCase):
    def env(self):
        from PIL import Image
        b=io.BytesIO();Image.new('RGB',(1280,720),'white').save(b,format='PNG')
        calls=[]
        def record(name):return lambda *a,**kw:calls.append((name,a,kw))
        page=SimpleNamespace(mouse=SimpleNamespace(**{k:record(k) for k in ['click','move','wheel','down','up']}),
                             keyboard=SimpleNamespace(press=record('press'),insert_text=record('insert_text')))
        observation={'image':b.getvalue(),'text':'HIDDEN DOM AND EVALUATOR CONTEXT'}
        official=SimpleNamespace(page=page,reset=lambda **kw:(observation,{'secret':'HIDDEN'}),
            step=lambda action:(observation,999,False,False,{'fail_error':''}),close=record('close'))
        actions=SimpleNamespace(create_none_action=lambda:{'action_type':'NONE'},
             create_stop_action=lambda text:{'action_type':'STOP','answer':text})
        grades=[]
        def grader(trajectory,config,page):grades.append((trajectory,config,page));return 1.0
        env=WebArenaLiteEnvironment('/tmp/fixture.json',environment=official,actions=actions,evaluator=grader)
        return env,calls,grades

    def test_screenshot_only_and_coordinates_are_absolute(self):
        env,calls,_=self.env();self.assertEqual(set(env.reset()),{'screenshot'})
        observation,reward,done,info=env.step('pyautogui.click(100,200)')
        self.assertEqual(calls,[('click',(100,200),{'button':'left','click_count':1})])
        self.assertEqual(set(observation),{'screenshot'});self.assertEqual(info,{})
        self.assertEqual(reward,0);self.assertFalse(done)

    def test_zero_coordinates_right_double_click_and_scroll(self):
        env,calls,_=self.env();env.reset()
        env.step("pyautogui.click(0,0,button='right')");env.step('pyautogui.doubleClick(10,20)')
        env.step('pyautogui.scroll(-3)')
        self.assertEqual(calls[0],('click',(0,0),{'button':'right','click_count':1}))
        self.assertEqual(calls[1][2]['click_count'],2);self.assertEqual(calls[-1],('wheel',(0,300),{}))

    def test_unicode_clipboard_paste_without_dom_or_browser_script(self):
        env,calls,_=self.env();env.reset();env.step("pyperclip.copy('hello world')");env.step("pyautogui.hotkey('ctrl','v')")
        self.assertEqual(calls,[('insert_text',('hello world',),{})])

    def test_programs_and_hidden_locator_access_are_rejected_before_input(self):
        env,calls,_=self.env();env.reset()
        for code in ['page.locator("secret").click()','import os;os.system("whoami")','pyautogui.click(x=get_secret(),y=1)']:
            with self.assertRaises((ValueError,SyntaxError)):env.step(code)
        self.assertEqual(calls,[])

    def test_final_answer_reaches_official_grader(self):
        env,calls,grades=self.env();env.reset();env.finish({'type':'done','answer':'42'})
        self.assertEqual(env.evaluate(),1);self.assertEqual(grades[0][0][-1],{'action_type':'STOP','answer':'42'})
        self.assertEqual(calls,[])
        with self.assertRaises(RuntimeError):env.finish({'type':'done'})

    def test_all_six_agents_preserve_terminal_answer(self):
        from additive.config import ARMS
        class AnswerClient(FakeClient):
            def complete(self,role,messages):
                if role=='solver':return {'action':{'type':'done','answer':'42'}}
                return super().complete(role,messages)
        for arm in ARMS:
            action=MinimalGUIAgent(make_config(arm),AnswerClient()).next_action('find answer',b'fake')
            self.assertEqual(action,{'type':'done','answer':'42'})

    def test_runner_does_not_discard_final_answer(self):
        class AnswerClient(FakeClient):
            def complete(self,role,messages):return {'action':{'type':'done','answer':'42'}}
        env,_,grades=self.env();env.live=False
        with workspace_temp() as d:
            result=run_episode(make_config('baseline'),AnswerClient(),env,task(),Path(d)/'episode')
        self.assertEqual(result['official_score'],1);self.assertEqual(grades[0][0][-1]['answer'],'42')


if __name__=='__main__':unittest.main()
