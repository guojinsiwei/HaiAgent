"""Regressions grounded in the Verified failure audit; no paid model calls."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from sage3 import Reply, Settings, Trace, run
from sage3.actions import parse, parse_sequence
from sage3.osworld import run_osworld
from sage3.surf import SurfEnvironment
from test_sage3 import Model, Desktop, native_desktop, png, CLICK, DONE

BLOCKED='computer.terminate(status="failure",answer="Application cannot open the required video format")'
SEQUENCE="""pyautogui.click(100,70)
pyautogui.hotkey('ctrl','a')
pyautogui.write('aws-invoice-2312.pdf')
pyautogui.click(100,150)"""


class WorkflowFixTests(unittest.TestCase):
    def test_complete_sequence_executes_in_order_and_counts_every_action(self):
        env=Desktop()
        model=Model([SEQUENCE,DONE])
        result=run('save invoice',env,model)
        self.assertEqual((result.status,result.actions),('verified',4))
        self.assertEqual([a.kind for a in env.actions],['click','hotkey','type','click'])
        self.assertEqual(env.actions[2].args['text'],'aws-invoice-2312.pdf')
        self.assertEqual(result.role_calls['solver'],2)

    def test_sequence_never_exceeds_action_budget_or_hides_remainder(self):
        env=Desktop()
        with TemporaryDirectory() as tmp:
            trace=Trace(Path(tmp)/'run')
            result=run('save invoice',env,Model([SEQUENCE]),trace=trace,settings=Settings(max_actions=3))
            self.assertEqual((result.status,result.actions),('action_limit',3))
            events=[json.loads(l) for l in (trace.directory/'events.jsonl').read_text().splitlines()]
            event=next(e for e in events if e['event']=='sequence_cancelled')
            self.assertEqual(len(event['remaining']),1)

    def test_sequence_stops_on_unacknowledged_action_without_dispatching_tail(self):
        env=Desktop()
        def execute(action):
            if env.actions:
                raise RuntimeError('missing GUI receipt')
            env.actions.append(action)
        env.execute=Mock(side_effect=execute)
        result=run('save invoice',env,Model([SEQUENCE]))
        self.assertEqual((result.status,result.actions),('execution_error',1))
        self.assertEqual(env.execute.call_count,2)

    def test_single_action_api_rejects_multi_action_without_silent_truncation(self):
        with self.assertRaisesRegex(ValueError,'multiple actions'):
            parse(SEQUENCE,png('white'))
        self.assertEqual(len(parse_sequence(SEQUENCE,png('white'))),4)

    def test_malformed_tail_or_mixed_terminal_dispatches_nothing(self):
        for raw in ("pyautogui.click(100,100); os.system('bad')",CLICK+'\n'+BLOCKED):
            env=Desktop()
            result=run('green',env,Model([raw,raw]))
            self.assertEqual(result.status,'protocol_error')
            self.assertEqual(env.actions,[])

    def test_infeasibility_ends_once_and_reaches_official_fail_grading(self):
        desktop=native_desktop(png('white'))
        desktop.evaluate.side_effect=lambda:float(desktop.step.call_args.args[0]=='FAIL')
        with TemporaryDirectory() as tmp:
            trace=Trace(Path(tmp)/'run')
            grade=run_osworld(desktop,{'id':'infeasible','instruction':'trim video in GIMP'},
                              Model([BLOCKED]),trace=trace)
            self.assertEqual((grade['episode_status'],grade['score']),('infeasible',1))
            self.assertEqual(desktop.step.call_args_list[-1].args,('FAIL',))
            desktop.evaluate.assert_called_once()
            self.assertLess(grade['project_calls'],10)

    def test_infeasibility_requires_native_done_acknowledgement(self):
        desktop=native_desktop(png('white'))
        desktop.step.side_effect=lambda *a,**k:({'screenshot':png('white')},0,False,{})
        with TemporaryDirectory() as tmp:
            grade=run_osworld(desktop,{'id':'a','instruction':'trim video'},Model([BLOCKED]),trace=Trace(Path(tmp)/'run'))
            self.assertEqual(grade['status'],'evaluation_error')
            desktop.evaluate.assert_not_called()

    def test_surf_fail_is_sent_to_guest_and_rejected_receipt_blocks_grading(self):
        env=SurfEnvironment.__new__(SurfEnvironment)
        env.controller=Mock()
        env.png=png('white')
        env.evaluate=Mock(return_value=1)
        env.controller.execute_python_command.return_value={'status':'error','returncode':1}
        with self.assertRaises(RuntimeError):env.step('FAIL')
        env.evaluate.assert_not_called()
        env.controller.execute_python_command.return_value={'status':'success','returncode':0}
        self.assertTrue(env.step('FAIL')[2])
        env.controller.execute_python_command.assert_called_with('FAIL')
        env.evaluate.assert_called_once()

    def test_denied_infeasibility_cannot_burn_entire_call_budget(self):
        model=Model([BLOCKED,BLOCKED])
        original=model.complete
        def complete(role,state,images):
            if role=='critic' and state['phase']=='review':
                return Reply(json.dumps(dict(accept=False,evidence='Try the open dialog',checks=[
                    dict(criterion=0,satisfied=False,evidence='alternative GUI route remains',frames=[state['current_frame_id']])])),100,20)
            return original(role,state,images)
        model.complete=complete
        result=run('trim video',Desktop(),model)
        self.assertEqual(result.status,'blocked')
        self.assertLess(result.calls,12)
        self.assertIsNone(result.answer)

    def test_screen_guess_cannot_become_hard_constraint(self):
        model=Model()
        original=model.complete
        def complete(role,state,images):
            if role=='converter':
                return Reply('{"obligations":["quit GIMP"],"constraints":["The target is the Ubuntu dock icon"]}',100,20)
            return original(role,state,images)
        model.complete=complete
        env=Desktop()
        result=run('hide the left dock inside GIMP',env,model)
        self.assertEqual(result.status,'verified')
        downstream=[state for role,state,_ in model.requests if role in {'planner','solver','monitor'}]
        self.assertTrue(downstream)
        for state in downstream:
            self.assertEqual(state['contract']['constraints'],[])
            self.assertEqual(state['original_task'],'hide the left dock inside GIMP')

    def test_original_task_survives_to_planner_solver_and_monitor(self):
        goal='hide the left dock inside GIMP'
        model=Model()
        run(goal,Desktop(),model)
        for role,state,_ in model.requests:
            if role in {'planner','solver','monitor'}:
                self.assertEqual(state['original_task'],goal)

    def test_critic_criteria_precede_and_are_isolated_from_completion_claim(self):
        model=Model()
        run('green',Desktop(),model)
        requests=[(s,i) for role,s,i in model.requests if role=='critic']
        self.assertEqual([s['phase'] for s,i in requests],['criteria','review'])
        self.assertEqual(requests[0][1],[])
        for state,_ in requests:
            self.assertNotIn('contract',state)
            self.assertNotIn('monitor',state)
        self.assertNotIn('untrusted_claim',requests[0][0])
        self.assertTrue(requests[1][0]['criteria'])

    def test_acceptance_with_missing_or_failed_criterion_is_rejected(self):
        for checks in ([],[dict(criterion=0,satisfied=False,evidence='not saved')],
                       [dict(criterion=1,satisfied=True,evidence='wrong check')]):
            with self.subTest(checks=checks):
                model=Model()
                original=model.complete
                def complete(role,state,images):
                    if role=='critic' and state['phase']=='review':
                        return Reply(json.dumps(dict(accept=True,evidence='looks done',checks=[dict(c,frames=[state['current_frame_id']]) for c in checks])),100,20)
                    return original(role,state,images)
                model.complete=complete
                result=run('green',Desktop(),model)
                self.assertEqual(result.status,'protocol_error')
                self.assertIsNone(result.answer)

    def test_checkpoints_outlive_recent_action_window_and_reach_planner(self):
        actions=[f'pyautogui.click({20+i*20},100)' for i in range(12)]+[DONE]
        model=Model(actions)
        original=model.complete
        seen=[]
        def complete(role,state,images):
            if role=='monitor':
                seen.append(state)
                n=len(seen)
                return Reply(json.dumps(dict(progress=True,replan=n==12,evidence='file copied',checkpoints=[
                    dict(item=f'dir{n}/file1',status='done',evidence='file visible')])),100,20)
            return original(role,state,images)
        model.complete=complete
        result=run('copy each file',Desktop(),model)
        self.assertEqual(result.status,'verified')
        last_solver=[s for role,s,_ in model.requests if role=='solver'][-1]
        self.assertEqual(len(last_solver['recent']),8)
        self.assertEqual(len(last_solver['checkpoints']),12)
        self.assertEqual(last_solver['checkpoints'][0]['item'],'dir1/file1')
        last_planner=[s for role,s,_ in model.requests if role=='planner'][-1]
        self.assertEqual(len(last_planner['checkpoints']),12)

    def test_failed_routes_survive_replanning_and_recovery_is_bounded(self):
        model=Model([CLICK]*12)
        result=run('green',Desktop(False),model)
        self.assertEqual(result.status,'stalled')
        self.assertEqual(result.actions,3)
        self.assertLess(result.calls,30)
        plans=[s for role,s,_ in model.requests if role=='planner']
        self.assertTrue(plans[-1]['failed_routes'])

    @unittest.skipUnless(os.environ.get('SAGE_TEST_CHROMIUM'),'requires installed Chromium')
    def test_invoice_sequence_really_types_and_saves_in_browser(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ['SAGE_TEST_CHROMIUM'],headless=True)
            try:
                page=browser.new_page(viewport=dict(width=640,height=360))
                page.set_content('''<input id="name" value="wrong.pdf.pdf" style="position:absolute;left:50px;top:50px;width:200px;height:40px">
                <button style="position:absolute;left:50px;top:130px;width:200px;height:40px" onclick="document.body.dataset.saved=document.getElementById('name').value">Save</button>''')
                class Browser:
                    def observe(self):return page.screenshot()
                    def execute(self,a):
                        if a.kind=='click':page.mouse.click(a.args['x'],a.args['y'])
                        elif a.kind=='hotkey':page.keyboard.press('Control+A')
                        elif a.kind=='type':page.keyboard.insert_text(a.args['text'])
                        else:raise AssertionError(a)
                result=run('save invoice',Browser(),Model([SEQUENCE,DONE]))
                self.assertEqual((result.status,result.actions),('verified',4))
                self.assertEqual(page.locator('body').get_attribute('data-saved'),'aws-invoice-2312.pdf')
            finally:
                browser.close()


if __name__=='__main__':unittest.main()
