"""Regression coverage for recoverable formats, API accounting and immutable intent."""
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from sage3 import Settings, Reply, Trace, run
from sage3.maintenance import RepairPolicy, export, ActionRecovery
from sage3.actions import parse
from test_sage3 import Model, Desktop, DONE, CLICK


class RepairModel(Model):
    def __init__(self, actions, repaired):
        super().__init__(actions)
        self.repaired = iter(repaired)
        self.repairs = []

    def complete(self, role, state, images):
        if role == "repair":
            self.repairs.append(state)
            text = next(self.repaired)
            if isinstance(text, Exception):
                raise text
            return Reply(text, 70, 15)
        return super().complete(role, state, images)


class MaintenanceTests(unittest.TestCase):
    def test_observed_wire_aliases_preserve_literal_parameters(self):
        png = Desktop().observe()
        for raw,kind,args in [
            ("pyautogui.click(x=100,y=100,_keys=['ctrl'])",'click',dict(x=100,y=100,modifiers=['ctrl'])),
            ('click(x=100,y=100)','click',dict(x=100,y=100)),
            ('pyautogui.right_click(x=100,y=100)','right_click',dict(x=100,y=100)),
            ('pyautogui.wait()','wait',dict(seconds=1)),
            ('Click the icon.pyautogui.click(x=100,y=100)','click',dict(x=100,y=100))]:
            with self.subTest(raw=raw):
                action = parse(raw,png)
                self.assertEqual((action.kind,action.args),(kind,args))

    def test_api_runs_before_reference_parser_and_validates_point_format(self):
        original = '{"action_type":"click","parameters":{"point":[100,100],"bbox":[50,50,150,150]}}'
        with TemporaryDirectory() as tmp:
            recovery = ActionRecovery(RepairPolicy(),Path(tmp)/'repair.jsonl')
            calls = []
            def request(state):
                calls.append(state)
                return CLICK
            action = recovery.repair(original,'action requires kind and args','frame',Desktop().observe(),3,request)
            self.assertEqual(action,parse(CLICK,Desktop().observe()))
            self.assertEqual(len(calls),1)

    def test_missing_target_reaches_api_but_invented_coordinate_is_rejected(self):
        with TemporaryDirectory() as tmp:
            recovery = ActionRecovery(RepairPolicy(),Path(tmp)/'repair.jsonl')
            calls=[]
            def request(state):
                calls.append(state)
                return CLICK
            self.assertIsNone(recovery.repair('Click Activities.','missing action','frame',Desktop().observe(),3,request))
            self.assertEqual(len(calls),2)

    @unittest.skipUnless(os.environ.get("SAGE_TEST_CHROMIUM"), "requires installed Chromium")
    def test_repair_continues_same_real_browser_without_reset(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw, TemporaryDirectory() as tmp:
            browser = pw.chromium.launch(executable_path=os.environ["SAGE_TEST_CHROMIUM"],headless=True)
            try:
                page = browser.new_page(viewport={"width":640,"height":360})
                page.set_content('<button style="position:absolute;left:50px;top:50px;width:150px;height:100px" onclick="document.body.style.background=\'lime\'">Go</button>')
                class Browser:
                    def observe(self):
                        return page.screenshot()
                    def execute(self, action):
                        page.mouse.click(action.args["x"],action.args["y"])
                model = RepairModel(['```json\n'+CLICK,DONE],[CLICK])
                result = run("green",Browser(),model,trace=Trace(Path(tmp)/"run"),repair=RepairPolicy())
                self.assertEqual((result.status,result.actions,result.repair_calls),("verified",1,1))
                with Image.open(BytesIO(page.screenshot())) as image:
                    self.assertEqual(image.convert("RGB").getpixel((500,300)),(0,255,0))
            finally:
                browser.close()

    def test_api_repair_continues_episode_and_records_original_and_usage(self):
        original = '```json\n'+CLICK
        with TemporaryDirectory() as tmp:
            trace = Trace(Path(tmp)/"run")
            model = RepairModel([original,DONE],[CLICK])
            env = Desktop()
            result = run("make green",env,model,trace=trace,repair=RepairPolicy())
            self.assertEqual((result.status,result.actions,result.calls),("verified",1,8))
            self.assertEqual((result.repair_calls,result.repaired_actions),(1,1))
            self.assertEqual((result.repair_input_tokens,result.repair_output_tokens),(70,15))
            self.assertEqual(result.tokens,925)
            self.assertEqual((result.project_calls,result.project_tokens),(7,840))
            self.assertEqual(model.repairs[0]["original_reply"],original)
            self.assertNotIn("contract",model.repairs[0])
            records=[json.loads(line) for line in (trace.directory/"repairs.jsonl").read_text().splitlines()]
            self.assertEqual([r["event"] for r in records],["requested","usage","validated"])
            self.assertEqual(records[0]["source_request"],3)
            self.assertEqual(records[0]["original_reply"],original)
            self.assertEqual(records[1]["input_tokens"],70)
            self.assertEqual(records[1]["output_tokens"],15)
            self.assertEqual(records[2]["repair_reply"],CLICK)
            self.assertTrue(json.loads((trace.directory/"result.json").read_text())["repair"])
            export(Path(tmp),Path(tmp)/"local-cases.jsonl")
            self.assertEqual(len((Path(tmp)/"local-cases.jsonl").read_text().splitlines()),3)

    def test_scalar_wait_and_hotkey_array_need_no_api_repair(self):
        cases=[('{"kind":"wait","args":3}','{"kind":"wait","args":{"seconds":3}}'),
               ('{"kind":"hotkey","args":["ctrl","a"]}','{"kind":"hotkey","args":{"keys":["ctrl","a"]}}')]
        for original,repaired in cases:
            with self.subTest(original=original),TemporaryDirectory() as tmp:
                result=run("green",Desktop(),RepairModel([original,DONE],[repaired]),
                           trace=Trace(Path(tmp)/"run"),repair=RepairPolicy())
                self.assertEqual((result.status,result.repair_calls),("verified",0))

    def test_changed_coordinates_are_rejected_before_gui_dispatch(self):
        original='```json\n'+CLICK
        changed='{"kind":"click","args":{"x":300,"y":200}}'
        with TemporaryDirectory() as tmp:
            env=Desktop()
            result=run("green",env,RepairModel([original,original],[changed,changed]),trace=Trace(Path(tmp)/"run"),
                       repair=RepairPolicy(attempts_per_error=1,calls_per_episode=2))
            self.assertEqual(result.status,"protocol_error")
            self.assertEqual(env.actions,[])
            self.assertEqual(result.repair_calls,2)

    def test_transport_failure_stops_with_unknown_usage_and_no_replay(self):
        with TemporaryDirectory() as tmp:
            model=RepairModel(['```json\n'+CLICK],[TimeoutError()])
            result=run("green",Desktop(),model,trace=Trace(Path(tmp)/"run"),repair=RepairPolicy())
            self.assertEqual((result.status,result.repair_calls,result.repair_unknown_usage),("model_error",1,1))
            self.assertIsNone(result.tokens)
            self.assertEqual(len(model.repairs),1)

    def test_project_request_limit_and_independent_repair_budget(self):
        original='```json\n{"kind":"wait","args":3}'
        fixed='{"kind":"wait","args":{"seconds":3}}'
        with TemporaryDirectory() as tmp:
            model=RepairModel([original],[fixed])
            result=run("green",Desktop(),model,trace=Trace(Path(tmp)/"cap"),repair=RepairPolicy(),
                       settings=Settings(max_calls=3))
            self.assertEqual((result.status,result.calls,result.project_calls,result.repair_calls),("call_limit",4,3,1))
            self.assertEqual(len(model.repairs),1)
            model=RepairModel([original,original],["invalid"])
            result=run("green",Desktop(),model,trace=Trace(Path(tmp)/"repair-cap"),
                       repair=RepairPolicy(attempts_per_error=2,calls_per_episode=1))
            self.assertEqual((result.status,result.repair_calls),("protocol_error",1))

    def test_ambiguous_narrative_and_modified_actions_cannot_be_invented(self):
        for original in ('Click Activities.',CLICK+'\n'+DONE,
                         '{"kind":"click","args":{"x":100,"y":100},"meta":{"unknown":true}}'):
            with self.subTest(original=original),TemporaryDirectory() as tmp:
                model=RepairModel([original,original],[CLICK,CLICK])
                env=Desktop()
                result=run("green",env,model,trace=Trace(Path(tmp)/"run"),repair=RepairPolicy(attempts_per_error=1))
                self.assertEqual(result.status,"protocol_error")
                self.assertEqual(len(model.repairs),2)
                self.assertEqual(env.actions,[])

    def test_repetition_uses_planning_and_default_mode_has_no_repair(self):
        with TemporaryDirectory() as tmp:
            model=RepairModel([CLICK]*5,[CLICK])
            result=run("green",Desktop(False),model,trace=Trace(Path(tmp)/"loop"),repair=RepairPolicy())
            self.assertEqual(result.actions,3)
            self.assertEqual(result.repair_calls,0)
            self.assertEqual(model.repairs,[])
            model=RepairModel(['```json\n'+CLICK]*2,[CLICK])
            result=run("green",Desktop(),model)
            self.assertEqual(result.status,"protocol_error")
            self.assertEqual(model.repairs,[])


if __name__=="__main__":
    unittest.main()
