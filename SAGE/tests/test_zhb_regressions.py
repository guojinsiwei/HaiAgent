"""Transferred failure patterns from the frozen ZH_B audit; no old agent imports."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sage3 import Reply, Settings, Trace, run
from sage3.actions import parse_sequence
from sage3.core import object_reply
from sage3.maintenance import ActionRecovery, RepairPolicy
from sage3.osworld import OSWorldEnvironment
from test_sage3 import Model, Desktop, native_desktop, png, CLICK, DONE


class ZHBRegressions(unittest.TestCase):
    def test_duplicate_role_fields_cannot_silently_override_native_decision(self):
        # ZH_B b7895e80… duplicated evidence_ids in structured role output.
        for raw in ('{"accept":false,"accept":true}',
                    '{"verdict":"accept","checks":{"evidence_ids":["E1"],"evidence_ids":["E999"]}}'):
            with self.subTest(raw=raw),self.assertRaisesRegex(ValueError,'duplicate JSON field'):
                object_reply(raw)

    def test_duplicate_monitor_fields_get_feedback_and_can_be_corrected(self):
        model=Model()
        original=model.complete
        attempts=[]
        def complete(role,state,images):
            if role=='monitor':
                attempts.append(state)
                if len(attempts)==1:
                    return Reply('{"progress":false,"progress":true,"replan":false,"evidence":"ambiguous"}',100,20)
            return original(role,state,images)
        model.complete=complete
        result=run('green',Desktop(),model)
        self.assertEqual(result.status,'verified')
        self.assertEqual(len(attempts),2)
        self.assertIn('duplicate JSON field',attempts[1]['format_feedback'])

    def test_observed_positional_timing_and_click_count_preserve_targets(self):
        # ZH_B 21ab7b40… (input interval), 04578141… (triple click).
        seq=parse_sequence("pyautogui.click(626,410,3); pyautogui.write('C1',0.1)",self.image())
        self.assertEqual([(a.kind,a.args) for a in seq],[('triple_click',{'x':626,'y':410}),('type',{'text':'C1'})])

    def test_observed_doubleclick_interval_and_rightclick_alias(self):
        seq=parse_sequence('pyautogui.doubleClick(433,291,0.15); pyautogui.rightclick(x=244,y=1046)',self.image())
        self.assertEqual([(a.kind,a.args) for a in seq],[('double_click',{'x':433,'y':291}),('right_click',{'x':244,'y':1046})])

    def test_observed_drag_positional_duration_and_left_button(self):
        # ZH_B 28cc3b7e… window repositioning.
        seq=parse_sequence("pyautogui.moveTo(1686,58); pyautogui.dragTo(1873,58,0.8,'left')",self.image())
        self.assertEqual((seq[0].kind,seq[0].args),('drag',dict(x=1686,y=58,to_x=1873,to_y=58)))
        with self.assertRaises(ValueError):
            parse_sequence("pyautogui.moveTo(10,20); pyautogui.dragTo(30,40,0.8,'right')",self.image())

    def test_observed_ctrl_and_shift_selection_keeps_both_modifiers(self):
        # ZH_B 347ef137… disjoint spreadsheet selection.
        seq=parse_sequence("pyautogui.keyDown('ctrl'); pyautogui.click(1252,544,shift=True); pyautogui.keyUp('ctrl')",self.image())
        self.assertEqual(seq[0].args,dict(x=1252,y=544,modifiers=['ctrl','shift']))

    def test_observed_key_list_preserves_sequential_keys_without_inventing_hotkey(self):
        # ZH_B 7ff48d5b… used write(['ctrl','a']) before an explicit hotkey.
        seq=parse_sequence("pyautogui.write(['ctrl','a']); pyautogui.hotkey('ctrl','a')",self.image())
        self.assertEqual([(a.kind,a.args) for a in seq],[
            ('press',{'key':'ctrl'}),('press',{'key':'a'}),('hotkey',{'keys':['ctrl','a']})])

    def test_held_modifier_on_keypress_is_not_dropped(self):
        seq=parse_sequence("pyautogui.keyDown('shift'); pyautogui.press('down',presses=2); pyautogui.keyUp('shift')",self.image())
        self.assertEqual([a.args for a in seq],[{'key':'down','modifiers':['shift']}]*2)

    def test_observed_repeated_escape_is_expanded_and_counted(self):
        seq=parse_sequence("pyautogui.press('esc', presses=2, interval=0.2)",self.image())
        self.assertEqual([a.args for a in seq],[{'key':'esc'},{'key':'esc'}])
        for count in ('True','0','-1','1000000',"'a'"):
            with self.subTest(count=count),self.assertRaises(ValueError):
                parse_sequence(f"pyautogui.press('esc',presses={count})",self.image())

    def test_declared_repetitions_in_one_sequence_are_not_misclassified_as_loop(self):
        env=Desktop(False)
        result=run('move down ten rows',env,Model(["pyautogui.press('down',presses=10)",DONE]))
        self.assertEqual((result.status,result.actions),('verified',10))
        self.assertTrue(all(a.args=={'key':'down'} for a in env.actions))

    def test_repeated_sequence_still_stops_and_cannot_bypass_budget(self):
        raw="pyautogui.press('down',presses=10)"
        env=Desktop(False)
        result=run('down',env,Model([raw]*6))
        self.assertEqual((result.status,result.actions),('stalled',10))
        env=Desktop(False)
        result=run('down',env,Model([raw]),settings=Settings(max_actions=4))
        self.assertEqual((result.status,result.actions),('action_limit',4))

    def test_small_keyboard_focus_changes_are_not_treated_as_identical_screen(self):
        # A global resized image can hide caret/selection changes during Tab navigation.
        from PIL import Image,ImageDraw
        from io import BytesIO
        class FocusDesktop(Desktop):
            def observe(self):
                image=Image.new('RGB',(640,360),'white')
                ImageDraw.Draw(image).line((10+len(self.actions)*5,20,10+len(self.actions)*5,30),fill='black')
                stream=BytesIO();image.save(stream,format='PNG');return stream.getvalue()
        env=FocusDesktop()
        result=run('navigate ten shapes',env,Model(["pyautogui.press('tab')"]*10+[DONE]))
        self.assertEqual((result.status,result.actions),('verified',10))

    def test_observed_wait_alias_and_long_wait_are_bounded_atoms(self):
        self.assertEqual(parse_sequence('pyautogui.wait(0.5)',self.image())[0].args,{'seconds':0.5})
        self.assertEqual([a.args for a in parse_sequence('pyautogui.sleep(65)',self.image())],
                         [{'seconds':30},{'seconds':30},{'seconds':5}])
        with self.assertRaises(ValueError):parse_sequence('pyautogui.sleep(301)',self.image())

    def test_equivalent_python_and_point_annotation_execute_once(self):
        # ZH_B f8cfa149… duplicated Python / JSON wire representations.
        raw='''```python
pyautogui.click(36,68)
pyautogui.sleep(5)
```
```json
{"action_type":"click","parameters":{"point":[36,68],"bbox":[8,45,64,92]}}
```'''
        seq=parse_sequence(raw,self.image())
        self.assertEqual([(a.kind,a.args) for a in seq],[('click',dict(x=36,y=68)),('wait',dict(seconds=5))])

    def test_observed_explicit_code_wait_suffix_preserves_both_steps(self):
        raw="```python\npyautogui.press('right')\n```\n```code\ncomputer.wait()\n```"
        seq=parse_sequence(raw,self.image())
        self.assertEqual([(a.kind,a.args) for a in seq],[('press',{'key':'right'}),('wait',{'seconds':1})])

    def test_conflicting_or_historical_blocks_cannot_be_concatenated(self):
        cases=['```python\npyautogui.click(10,20)\n```\n```python\npyautogui.click(30,40)\n```',
               '```python\npyautogui.click(10,20)\n```\n```json\n{"action_type":"click","parameters":{"point":[30,40]}}\n```']
        for raw in cases:
            with self.subTest(raw=raw),self.assertRaises(ValueError):parse_sequence(raw,self.image())

    def test_format_repair_cannot_remove_conditional_guards_or_non_gui_program(self):
        for raw in ('if False: pyautogui.click(100,100)',
                    "for i in range(3): pyautogui.click(100,100)",
                    "import pyautogui, os\npyautogui.click(100,100)",
                    "os.system('x')\npyautogui.click(100,100)"):
            with self.subTest(raw=raw),TemporaryDirectory() as tmp:
                recovery=ActionRecovery(RepairPolicy(),Path(tmp)/'repair.jsonl')
                action=recovery.repair(raw,'bad syntax','frame',self.image(),3,lambda state:CLICK)
                self.assertIsNone(action)
                events=[json.loads(l)['event'] for l in (Path(tmp)/'repair.jsonl').read_text().splitlines()]
                self.assertNotIn('validated',events)

    def test_multiline_source_is_pasted_without_newline_autoindent_keystrokes(self):
        desktop=native_desktop(self.image())
        text='if flag:\n    print("ok")\n'
        env=OSWorldEnvironment(desktop,{'screenshot':self.image()})
        env.execute(parse_sequence('pyautogui.write('+repr(text)+')',self.image())[0])
        command=desktop.step.call_args.args[0]
        self.assertIn('_sage_text = '+repr(text[:-1] if text.endswith('\n') else text),command)
        self.assertIn('clipboard_append',command)
        self.assertNotIn('pyautogui.write',command)

    def test_critic_rejects_invented_frame_then_can_correct_reference(self):
        model=Model()
        original=model.complete
        reviews=[]
        def complete(role,state,images):
            if role=='critic' and state['phase']=='review':
                reviews.append(state)
                frame='F999-never-shown' if len(reviews)==1 else state['current_frame_id']
                return Reply(json.dumps(dict(accept=True,evidence='visible check',checks=[
                    dict(criterion=0,satisfied=True,evidence='visible check',frames=[frame])])),100,20)
            return original(role,state,images)
        model.complete=complete
        result=run('green',Desktop(),model)
        self.assertEqual(result.status,'verified')
        self.assertEqual(len(reviews),2)
        self.assertIn('actually shown',reviews[1]['format_feedback'])

    def test_old_frame_requires_actual_inspection_before_use(self):
        model=Model()
        original=model.complete
        def complete(role,state,images):
            if role=='critic' and state['phase']=='review':
                return Reply(json.dumps(dict(accept=True,evidence='old state',checks=[dict(
                    criterion=0,satisfied=True,evidence='old state',frames=[state['available_frames'][0]])])),100,20)
            return original(role,state,images)
        model.complete=complete
        result=run('green',Desktop(),model)
        self.assertEqual(result.status,'protocol_error')
        self.assertIsNone(result.answer)

    def test_truncated_solver_reply_and_transport_failure_never_dispatch(self):
        for transport in (False,True):
            model=Model()
            original=model.complete
            attempts=[]
            def complete(role,state,images):
                if role=='solver':
                    attempts.append(role)
                    if transport:raise TimeoutError('historic provider timeout')
                    return Reply(CLICK,100,8192,'length')
                return original(role,state,images)
            model.complete=complete
            env=Desktop()
            result=run('green',env,model)
            self.assertEqual(env.actions,[])
            self.assertEqual(result.status,'model_error' if transport else 'protocol_error')
            self.assertEqual(len(attempts),1 if transport else 2)
            if transport:self.assertIsNone(result.project_tokens)

    @unittest.skipUnless(os.environ.get('SAGE_TEST_CHROMIUM'),'requires installed Chromium')
    def test_ten_declared_keys_reach_real_browser_even_on_unchanged_screen(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ['SAGE_TEST_CHROMIUM'],headless=True)
            try:
                page=browser.new_page(viewport=dict(width=640,height=360))
                page.set_content('''<body tabindex="0" data-count="0"><script>
                document.addEventListener('keydown',e=>{if(e.key==='ArrowDown'){
                  document.body.dataset.count=String(Number(document.body.dataset.count)+1);e.preventDefault();}});
                </script></body>''')
                page.locator('body').focus()
                class Browser:
                    def observe(self):return page.screenshot()
                    def execute(self,action):
                        if action.kind!='press' or action.args['key']!='down':raise AssertionError(action)
                        page.keyboard.press('ArrowDown')
                result=run('down ten times',Browser(),Model(["pyautogui.press('down',presses=10)",DONE]))
                self.assertEqual((result.status,result.actions),('verified',10))
                self.assertEqual(page.locator('body').get_attribute('data-count'),'10')
            finally:browser.close()

    @staticmethod
    def image():
        from io import BytesIO
        from PIL import Image
        stream=BytesIO();Image.new('RGB',(1920,1080),'white').save(stream,format='PNG')
        return stream.getvalue()


if __name__=='__main__':unittest.main()
