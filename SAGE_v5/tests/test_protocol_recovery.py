"""Observed protocol regressions, including rejection of ambiguous/unsafe input."""
import importlib
from pathlib import Path
from types import SimpleNamespace
import unittest
from test_workflow import png

name='sage5' if (Path(__file__).resolve().parents[1]/'src/sage5').is_dir() else 'sage6'
actions=importlib.import_module(name+'.actions')
client=importlib.import_module(name+'.client')
osworld=importlib.import_module(name+'.osworld')


class RecoveryTests(unittest.TestCase):
    def test_monitor_readonly_echo_does_not_change_goal_or_verdict(self):
        roles=importlib.import_module(name+'.roles')
        memory=importlib.import_module(name+'.memory')
        goals=memory.Goals();goals.initialize(['Create a row called "Total"'])
        state={'checkpoints':goals.payload()}
        original=state['checkpoints'][0]
        point={**original,'status':'blocked','evidence':'not entered'}
        value=dict(progress=False,replan=True,evidence='wrong cell',checkpoints=[point])
        normalized=roles.normalize_reply('monitor',value,state)
        goals.validate(normalized)
        self.assertEqual(normalized['checkpoints'],[dict(id='g0',status='blocked',evidence='not entered')])
        self.assertEqual(value['checkpoints'][0]['item'],original['item'])
        self.assertEqual(goals.payload(),state['checkpoints'])
        point['item']=original['item'].replace('"','\\"')
        goals.validate(roles.normalize_reply('monitor',value,state))
        for field,changed in [('item','Different goal'),('id','invented'),('extra','invented')]:
            bad=dict(value,checkpoints=[{**original,'status':'blocked','evidence':'observed',field:changed}])
            with self.subTest(field=field),self.assertRaises(ValueError):
                goals.validate(roles.normalize_reply('monitor',bad,state))

    def test_identical_representations_execute_once(self):
        reply="```python\npyautogui.click(2,3,_keys=['shift'])\n```\nCorrection:\n```python\nimport pyautogui\npyautogui.keyDown('shift');pyautogui.click(2,3);pyautogui.keyUp('shift')\n```"
        parsed=actions.parse_sequence(reply,png())
        self.assertEqual(parsed,[actions.Action('click',dict(x=2,y=3,modifiers=['shift']))])

    def test_unclosed_fence_requires_complete_valid_action_body(self):
        raw="The search bar is visible.```pyautogui.write('terminal', interval=0.05); pyautogui.press('enter')"
        self.assertEqual([a.kind for a in actions.parse_sequence(raw,png())],['type','press'])
        with self.assertRaises(ValueError):
            actions.parse_sequence("```python\npyautogui.click(1,2)\npyautogui.write(",png())

    def test_different_cursor_start_is_ambiguous(self):
        with self.assertRaisesRegex(ValueError,'ambiguous'):
            actions.parse_sequence('```python\npyautogui.dragTo(5,6)\n```\n```python\npyautogui.moveTo(1,2);pyautogui.dragTo(5,6)\n```',png())

    def test_native_cursor_drag_and_modifier_release(self):
        action=actions.parse("pyautogui.keyDown('ctrl');pyautogui.dragTo(5,6,button='left');pyautogui.keyUp('ctrl')",png())
        self.assertEqual(action,actions.Action('drag_to',dict(x=5,y=6,modifiers=['ctrl'])))
        env=osworld.OSWorldEnvironment.__new__(osworld.OSWorldEnvironment)
        env.png=png();commands=[];env.step=commands.append
        env.execute(action)
        self.assertEqual(commands,["pyautogui.keyDown('ctrl')","pyautogui.dragTo(5,6,duration=0.5)","pyautogui.keyUp('ctrl')"])
        commands=[]
        def fail(command):
            commands.append(command)
            if '.dragTo' in command:raise RuntimeError('guest failed')
        env.step=fail
        with self.assertRaises(RuntimeError):env.execute(action)
        self.assertEqual(commands[-1],"pyautogui.keyUp('ctrl')")

    def test_complete_mouse_gesture_preserves_endpoints_and_modifier(self):
        parsed=actions.parse_sequence("pyautogui.keyDown('ctrl');pyautogui.moveTo(1,2);pyautogui.mouseDown();pyautogui.moveTo(5,6,duration=0.4);pyautogui.mouseUp();pyautogui.keyUp('ctrl')",png())
        self.assertEqual(parsed,[actions.Action('drag',dict(x=1,y=2,to_x=5,to_y=6,modifiers=['ctrl']))])

    def test_partial_ambiguous_and_unsafe_gestures_remain_rejected(self):
        for text in [
            'pyautogui.FAILSAFE=False;time.sleep(5)',
            "pyautogui.moveTo(1,2);pyautogui.mouseDown();pyautogui.moveTo(5,6)",
            "pyautogui.moveTo(1,2);pyautogui.mouseDown(button='right');pyautogui.moveTo(5,6);pyautogui.mouseUp()",
            "pyautogui.moveTo(1,2);pyautogui.mouseDown();pyautogui.click(1,2);pyautogui.moveTo(5,6);pyautogui.mouseUp()",
            'pyautogui.dragTo(99999,6)',
            'I will select the data and insert a chart.',
        ]:
            with self.subTest(text=text),self.assertRaises(ValueError):actions.parse_sequence(text,png())

    def test_json_constraint_only_for_solver_format_retry(self):
        class Transport:
            def __init__(self):self.calls=[];self.chat=SimpleNamespace(completions=self)
            def create(self,**kwargs):
                self.calls.append(kwargs)
                return SimpleNamespace(usage=SimpleNamespace(prompt_tokens=1,completion_tokens=1),
                    choices=[SimpleNamespace(message=SimpleNamespace(content='{}'),finish_reason='stop')])
        sdk=Transport();actor=client.OpenCUAClient(base_url='',api_key='',client=sdk)
        actor.complete('solver',{'format_feedback':'repeat blocked, choose another route'},[])
        self.assertNotIn('response_format',sdk.calls[-1])
        actor.complete('solver',{'format_feedback':'missing action','action_format_retry':True},[])
        self.assertEqual(sdk.calls[-1]['response_format'],{'type':'json_object'})
        prompt=sdk.calls[-1]['messages'][0]['content']
        self.assertNotIn('python code block',prompt)
        self.assertNotIn('computer.terminate',prompt)
        self.assertIn('original_task is authoritative',prompt)
        actor.complete('critic',{'phase':'review','format_feedback':'bad verdict'},[])
        self.assertNotIn('response_format',sdk.calls[-1])
        if name=='sage6':
            actor.complete('solver',{'action_format_retry':True,'_local_operation':'reason'},[])
            self.assertNotIn('response_format',sdk.calls[-1])
            self.assertNotIn('Kinds and exact args',sdk.calls[-1]['messages'][0]['content'])

    def test_episode_clears_format_retry_after_valid_action(self):
        core=importlib.import_module(name+'.core')
        runtime=importlib.import_module(name+'.runtime')
        workflow=importlib.import_module(name+'.workflow')
        class Model:
            def __init__(self):self.states=[]
            def complete(self,role,state,images):
                self.states.append(state)
                text=['I will wait.', '{"kind":"wait","args":{"seconds":1}}',
                      'pyautogui.click(2,3)'][len(self.states)-1]
                return core.Reply(text,1,1)
        model=Model()
        episode=runtime.Episode('task',None,model,workflow.default_workflow(),core.Settings(),None)
        episode.frame=png();episode.frame_id='current'
        self.assertEqual(episode.solve().kind,'wait')
        self.assertEqual(episode.solve().kind,'click')
        self.assertEqual([s['action_format_retry'] for s in model.states],[False,True,False])


if __name__=='__main__':unittest.main()
