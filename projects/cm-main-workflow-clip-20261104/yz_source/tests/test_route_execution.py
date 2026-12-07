"""Offline route compliance tests with the real Python -> Node -> native Solver path."""
import base64
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from python.route_actions import action_operations
from python.runtime import ControllerBridge, MeteredClient
from python.suz_agent import SUZAgent
from test_runtime import configuration, response
from test_five_roles import ScriptedRoles, screenshot


class RouteScript(ScriptedRoles):
    def __init__(self, mode='implements'):
        super().__init__()
        self.mode = mode

    def __call__(self, payload):
        result = super().__call__(payload)
        call = self.calls[-1]
        role, ctx = call['role'], call['context']
        if role == 'solver':
            commands = ['pyautogui.scroll(-2)', 'pyautogui.scroll(-3)',
                        'pyautogui.click(20,20)', 'pyautogui.hotkey("ctrl","f")',
                        'pyautogui.write("report")', 'pyautogui.sleep(1)']
            command = commands[min(self.solver_count-1, len(commands)-1)]
            if self.mode == 'deviates' and self.solver_count >= 3:
                command = 'pyautogui.scroll(-2)'
            return response('## Observation\nSynthetic fixture\n## Thought\nFollow the contract\n'
                            '## Action\nI used search\n```python\n' + command + '\n```')
        value = json.loads(result['choices'][0]['message']['content'])
        if role == 'planner' and ctx['planner']['active_route']:
            route = ctx['planner']['active_route']['id']
            ids = sorted((eid for eid, row in ctx['evidence'].items() if row['semanticRoute'] == route),
                         key=lambda x: int(x[1:]))[-4:]
            attempt = ctx['route_execution']['active']
            kind = 'local_repair' if attempt and attempt['replan_requested'] else 'switch'
            value['execution_decision'] = dict(kind=kind, reason='Use observed execution evidence',
                evidence_ids=ids, next_step='Correct current interaction and observe')
            if kind == 'switch':
                value['execution_decision']['contract'] = dict(route_id='N1', change='Use page search',
                    expected_observation='Report found in the result', max_actions=3,
                    goal_test=dict(goal_ids=['G0'],missing_evidence='Requested report location',
                        hypothesis='Search reveals the requested report',support_when='Report identity visible',
                        refute_when='Completed search explicitly reports no report on this page'),
                    action_pattern=[{'op':'hotkey','args':['ctrl','f']},{'op':'type','args':['report']}])
            else:
                value['new_routes'] = []
                value['evaluations'] = [dict(route_id=r['id'], suitability=.9 if r['id']==route else .1,
                    disposition='retain', reason='Repair the current route', evidence_ids=ids) for r in ctx['retained_routes']]
        if role == 'monitor':
            latest = ctx['latest_transition_id']
            value['evidence_ids'] = [latest]
            if ctx.get('route_execution_review_required'):
                attempt = ctx['route_execution']['active']
                ids = attempt['evidence_ids']
                done = len(ids) == 3 and self.mode == 'implements'
                status = 'implemented' if done else 'deviated' if self.mode=='deviates' else 'preparing'
                if self.mode != 'monitor_error':
                    value['route_execution_review'] = dict(attempt_id=attempt['id'], route_id=attempt['route_id'],
                        status=status, evidence_ids=ids,
                        frame_ids=list(dict.fromkeys(f for eid in ids for f in ctx['evidence'][eid]['frame_ids'])),
                        observed_difference='Synthetic fixture assessment', reason='Scripted action and image assessment',
                        outcome='supported' if done else 'unknown', outcome_reason='Synthetic expected result',
                        goal_assessment=dict(status='unknown',goal_ids=[],evidence_ids=[],reason='Synthetic task progress remains unknown'))
        return response(json.dumps(value))


class RouteExecutionTests(unittest.TestCase):
    def test_trace_uses_real_code_and_ignores_comments_and_nested_code_text(self):
        rows = action_operations(['pyautogui.scroll(-2) # pyautogui.hotkey("ctrl","f")',
                                  'pyautogui.write("pyautogui.hotkey(\'ctrl\',\'f\')")'])
        self.assertEqual([r['op'] for r in rows], ['scroll','type'])
        self.assertEqual(rows[1]['args'], ["pyautogui.hotkey('ctrl','f')"])

    def test_trace_normalizes_keyboard_text_aliases_and_keyword_arguments(self):
        rows = action_operations(['import pyautogui\npyautogui.typewrite(message="report", interval=.1)\n'
            'pyautogui.press(keys="enter")\npyperclip.copy("report")\npyautogui.hotkey("ctrl", "v")'])
        self.assertEqual([(r['op'],r['args']) for r in rows],
            [('type',['report']),('press',['enter']),('clipboard',['report']),('hotkey',['ctrl','v'])])
        self.assertEqual(action_operations(['WAIT'])[0]['op'],'sleep')
        self.assertEqual(action_operations(['DONE']),[])

    def test_trace_rejects_dynamic_and_non_native_programs_without_execution(self):
        for code in ['if True:\n pyautogui.click(1,1)', 'pyautogui.write(str(1))',
                     'eval("pass")', 'pyautogui.click(**params)', 'import os', 'os.system("echo no")']:
            with self.subTest(code=code), self.assertRaises((ValueError, SyntaxError)):
                action_operations([code])

    def test_bridge_overwrites_forged_operations_before_storing_native_evidence(self):
        with tempfile.TemporaryDirectory() as root:
            cfg=configuration();cfg['route_execution']=True
            bridge=ControllerBridge(root,'route','inspect desktop',cfg)
            try:
                bridge.call('observe',value={'base64':base64.b64encode(screenshot()).decode()})
                bridge.call('propose',value={'actions':['pyautogui.scroll(-2)'],
                    'description':'I searched', 'actionOperations':[{'op':'hotkey','args':['ctrl','f']}]})
                pending=bridge.call('snapshot')['pendingAction']
                self.assertEqual(pending['action']['operations'][0]['op'],'scroll')
                bridge.call('observe',value={'base64':base64.b64encode(screenshot(1)).decode(),
                                            'receipt':{'status':'success','publicMessage':'dispatched'}})
                self.assertEqual(bridge.call('snapshot')['evidence']['E1']['action']['operations'][0]['op'],'scroll')
            finally:bridge.close()

    def run_scenario(self, mode):
        with tempfile.TemporaryDirectory() as root:
            cfg=configuration();cfg.update(route_execution=True,structured_context=True,adaptive_recovery=True,
                monitor_every=99,route_window=2)
            script=RouteScript(mode);meter=MeteredClient(cfg,root,sender=script)
            agent=SUZAgent(cfg,root,client=meter)
            try:
                with patch('urllib.request.urlopen',side_effect=AssertionError('offline only')):
                    for step in range(6):
                        result=agent.predict('inspect desktop',{'screenshot':screenshot(step)})
                        self.assertNotEqual(result[1],['FAIL'],result)
                        agent.record_feedback('success','native dispatch fixture')
                snap=agent.bridge.call('snapshot')
                self.assertEqual(len(script.calls),len(meter.calls))
                self.assertEqual(len(snap['transitions']),5)
                return snap,script
            finally:agent.close()

    def test_actual_agent_scheduling_preserves_preparation_and_records_one_implementation(self):
        snap,script=self.run_scenario('implements')
        self.assertEqual(snap['routeExecution']['counts']['implemented'],1)
        self.assertEqual(snap['routeExecution']['counts']['supported'],1)
        self.assertEqual(len(script.role_calls('planner')),2)
        self.assertEqual(snap['routeExecution']['active']['evidence_ids'],['E3','E4','E5'])
        self.assertEqual(snap['planner']['implementedSwitches'],1)
        self.assertEqual(snap['planner']['switches'],1)
        self.assertEqual([c['context']['frame_id'] for c in script.role_calls('monitor')],['F3','F4','F5'])

    def test_actual_agent_returns_unimplemented_attempt_to_planner_for_same_route_repair(self):
        snap,script=self.run_scenario('deviates')
        self.assertEqual(snap['routeExecution']['counts']['unimplemented'],1)
        self.assertEqual(snap['routeExecution']['counts']['implemented'],0)
        self.assertEqual(snap['routeExecution']['last_decision']['kind'],'local_repair')
        self.assertEqual(snap['planner']['active'],'D2')
        self.assertEqual(len(script.role_calls('planner')),3)

    def test_actual_agent_bounds_monitor_repairs_and_does_not_count_failed_checks(self):
        snap,script=self.run_scenario('monitor_error')
        self.assertEqual(snap['routeExecution']['counts']['inconclusive'],1)
        self.assertEqual(snap['routeExecution']['counts']['implemented'],0)
        self.assertEqual(len(script.role_calls('monitor')),6)
        self.assertEqual(snap['routeExecution']['last_decision']['kind'],'local_repair')
        self.assertIsNone(snap['halted'])

    def test_release_enables_protocol_and_copies_actual_controller_and_trace_parser(self):
        spec=importlib.util.spec_from_file_location('stage_routes',Path('scripts/stage_critic_release.py'))
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);cfg=configuration();cfg.update(shared_budget={'total_limit_cny':800})
            original=root/'input.json';original.write_text(json.dumps(cfg));destination=root/'release'
            mod.stage(destination,original);saved=json.loads((destination/'model-config.json').read_text())
            self.assertTrue(saved['route_execution']);self.assertTrue(saved['structured_context'])
            self.assertTrue(saved['hld_controls'])
            for key in ('budget_cny','shared_budget','solver_model','role_model','max_steps'):
                self.assertEqual(saved[key],cfg[key])
            for name in ('src/route-execution.mjs','src/controller.mjs','python/route_actions.py','python/runtime.py',
                         'src/gui-controls.mjs','src/gui-control-prompts.mjs','python/gui_controls.py'):
                self.assertEqual((destination/name).read_bytes(),Path(name).read_bytes())


if __name__=='__main__':unittest.main()
