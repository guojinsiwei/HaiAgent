"""Independent regression fixtures for the new five-role runtime and graph learning."""
import ast
import base64
from dataclasses import replace
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from PIL import Image
from sage3 import Graph, Settings, Reply, Trace, OpenCUAClient, run
from sage3.actions import parse, parse_sequence
from sage3.evolution import Trial, assess, evolve
from sage3.osworld import run_osworld


def png(color):
    stream = BytesIO()
    Image.new("RGB", (640, 360), color).save(stream, "PNG")
    return stream.getvalue()


def native_desktop(image):
    desktop = Mock(action_space="pyautogui")
    desktop.controller.retry_times = 3
    desktop.controller.execute_python_command.return_value = {"status":"success","returncode":0}
    desktop.reset.return_value = {"screenshot":image}
    desktop.controller.get_screenshot.return_value = image
    def step(command, **kwargs):
        if command not in {"WAIT","DONE"}:
            desktop.controller.execute_python_command(command)
        return {"screenshot":image},0,command in {"DONE","FAIL"},{}
    desktop.step.side_effect = step
    return desktop


class Desktop:
    def __init__(self, changing=True):
        self.actions = []
        self.changing = changing

    def observe(self):
        return png("green" if self.actions and self.changing else "white")

    def execute(self, action):
        self.actions.append(action)


CLICK = '{"kind":"click","args":{"x":100,"y":100}}'
DONE = '{"kind":"done","args":{"answer":"complete"}}'


class Model:
    def __init__(self, actions=None, child=None):
        self.actions = iter(actions or [CLICK, DONE])
        self.requests = []
        self.child = child

    def complete(self, role, state, images):
        self.requests.append((role, state, images))
        values = {"converter": '{"obligations":["make green"],"constraints":[]}',
                  "planner": "Click the control and check for green.",
                  "monitor": '{"progress":true,"replan":false,"evidence":"green is visible"}',
                  "critic": '{"accept":true,"evidence":"green background is visible","checks":[{"criterion":0,"satisfied":true,"evidence":"green visible"}]}'}
        if role == 'critic' and state.get('phase')=='criteria':
            return Reply('{"criteria":[{"requirement":"task","target":"background","check":"verify green"}]}',100,20)
        if role == "solver":
            text = next(self.actions)
        elif role == "evolution":
            text = json.dumps({"graph": self.child.to_dict(), "reason": "Reuse simple route until Monitor detects a problem."})
        else:
            text = values[role]
        if role=='critic' and state.get('phase')=='review':
            value=json.loads(text)
            for check in value.get('checks',[]):check['frames']=[state['current_frame_id']]
            text=json.dumps(value)
        return Reply(text, 100, 20)


class Sage3Tests(unittest.TestCase):
    def test_five_roles_execute_and_critic_owns_acceptance(self):
        model = Model()
        desktop = Desktop()
        result = run("make green", desktop, model)
        self.assertEqual(result.status, "verified")
        self.assertEqual([r for r, _, _ in model.requests],
                         ["converter", "planner", "solver", "monitor", "solver", "critic", "critic"])
        self.assertEqual((result.calls, result.actions, result.tokens), (7, 1, 840))
        self.assertEqual(set(result.role_calls), {"converter", "planner", "solver", "monitor", "critic"})

    def test_graph_edge_edit_changes_real_call_order(self):
        graph = replace(Graph(), begin=("converter", "solver"), advance=("planner", "monitor", "solver"))
        model = Model()
        result = run("make green", Desktop(), model, graph=graph)
        self.assertEqual(result.status,"verified")
        self.assertEqual([r for r, _, _ in model.requests],
                         ["converter", "solver", "planner", "monitor", "solver", "critic", "critic"])
        for change in ({"finish": ("solver",)}, {"advance": ("solver",)}, {"begin": ("planner", "solver")}):
            with self.assertRaises(ValueError):
                replace(Graph(), **change)

    def test_request_caps_transport_unknown_and_truncation(self):
        model = Model()
        result = run("green",Desktop(),model,settings=Settings(max_calls=3))
        self.assertEqual((result.status,result.calls,result.actions),("call_limit",3,1))
        model.complete = Mock(side_effect=TimeoutError)
        result = run("green",Desktop(),model)
        self.assertEqual((result.status,result.calls,result.tokens),("model_error",1,None))
        model.complete = Mock(return_value=Reply("{}",10,8192,"length"))
        result = run("green",Desktop(),model)
        self.assertEqual((result.status,result.calls,result.tokens),("protocol_error",2,16404))

    def test_repeated_click_is_blocked_and_alternative_executes(self):
        other = '{"kind":"click","args":{"x":300,"y":200}}'
        model = Model([CLICK]*4+[other,DONE])
        desktop = Desktop(changing=False)
        result = run("green",desktop,model)
        self.assertEqual(result.status,"verified")
        self.assertEqual(len(desktop.actions),4)
        self.assertEqual(desktop.actions[-1].args,{"x":300,"y":200})
        self.assertTrue(any("Repeated control" in str(state) for _,state,_ in model.requests))

    def test_critic_cannot_skip_missing_evidence_or_repeated_completion(self):
        model = Model([DONE,DONE])
        original = model.complete
        def reject(role,state,images):
            if role=="critic" and state.get("phase")=="review":
                return Reply(json.dumps(dict(accept=False,evidence='save is missing',checks=[dict(criterion=0,satisfied=False,evidence='save missing',frames=[state['current_frame_id']])])),100,20)
            return original(role,state,images)
        model.complete=reject
        result=run("green",Desktop(),model)
        self.assertEqual(result.status,"unverified")
        self.assertIsNone(result.answer)

    def test_native_parser_validates_complete_sequences_without_truncation(self):
        image=png("white")
        for text in (CLICK,
                     '```python\npyautogui.click(100,100)\n```'):
            self.assertEqual(parse(text,image).kind,"click")
        self.assertEqual(parse('pyautogui.moveTo(10,20); pyautogui.dragTo(30,40,duration=0.5)',image).kind,"drag")
        self.assertEqual([a.kind for a in parse_sequence('import pyautogui, time\npyautogui.click(20,30)\ntime.sleep(3)',image)],["click","wait"])
        text='Select it.\npyautogui.click(100,100)\npyautogui.write("vase.png")'
        self.assertEqual([a.kind for a in parse_sequence(text,image)],['click','type'])
        with self.assertRaises(ValueError):
            parse(text,image)
        self.assertEqual(parse('computer.wait()',image).kind,"wait")
        self.assertEqual(parse('computer.terminate(status="success",answer="ok")',image).kind,"done")
        self.assertEqual(parse('pyautogui.click(20,30,clicks=2)',image).kind,"double_click")
        for text in ('pyautogui.click(100,100)\npyautogui.click(9999,0)',
                     '```python\nimport os\nos.system("x")\n```',
                     'pyautogui.write(str(123))', '{"kind":"wait","args":{"seconds":99}}'):
            with self.assertRaises(ValueError):
                parse(text,image)

    def test_protocol_variants_observed_in_real_runs(self):
        image=png("white")
        cases=[('Explanation. {"kind":"click","args":{"x":"100","y":"100"}}',"click",{"x":100,"y":100}),
               ('{"kind":"wait","args":3}',"wait",{"seconds":3}),
               ('{"kind":"hotkey","args":["Ctrl+A"]}',"hotkey",{"keys":["ctrl","a"]}),
               ('{"kind":"drag","args":{"x":10,"y":20,"x2":30,"y2":40,"to_y":40}}',"drag",{"x":10,"y":20,"to_x":30,"to_y":40}),
               ('pyautogui.tripleClick(100,100)',"triple_click",{"x":100,"y":100}),
               ('pyautogui.scroll(-3)',"scroll",{"dx":0,"dy":360}),
               ('pyautogui.hscroll(2,x=100,y=100)',"scroll",{"dx":240,"dy":0,"x":100,"y":100}),
               ('pyautogui.hotkey("Ctrl","minus")',"hotkey",{"keys":["ctrl","-"]}),
               ('pyautogui.press(keys="Home")',"press",{"key":"home"}),
               ('pyautogui.write(message="data")',"type",{"text":"data"}),
               ('pyautogui.sleep(20)',"wait",{"seconds":20}),
               ('pyautogui.keyDown("ctrl"); pyautogui.click(100,100); pyautogui.keyUp("ctrl")',"click",{"x":100,"y":100,"modifiers":["ctrl"]}),
               ('{"kind":"click","args":{"x":100,"y":100},"modifiers":["ctrl"]}',"click",{"x":100,"y":100,"modifiers":["ctrl"]}),
               ('{"kind":"scroll","args":{"dx":0,"dy":-300},"meta":{"ctrl":true}}',"scroll",{"dx":0,"dy":-300,"modifiers":["ctrl"]}),
               ('{"kind":"scroll","args":{"dx":0,"dy":-300},"with_ctrl":true}',"scroll",{"dx":0,"dy":-300,"modifiers":["ctrl"]})]
        for text,kind,args in cases:
            with self.subTest(text=text):
                action=parse(text,image)
                self.assertEqual((action.kind,action.args),(kind,args))
        for text in ('{"kind":"drag","args":{"x":10,"y":20,"to_x":30,"to_y":40,"y2":80}}',
                     '{"kind":"click","args":{"x":10,"x":30,"y":20}}',
                     '{"kind":"click","args":{"x":10,"y":20},"meta":{"unknown":true}}',
                     'pyautogui.keyDown("ctrl"); pyautogui.click(10,20)',
                     'pyautogui.keyUp("ctrl"); pyautogui.click(10,20)'):
            with self.subTest(text=text),self.assertRaises(ValueError):
                parse(text,image)

    def test_modifier_and_triple_click_reach_official_action_adapter(self):
        from sage3.osworld import OSWorldEnvironment
        image=png("white")
        desktop=native_desktop(image)
        env=OSWorldEnvironment(desktop,{"screenshot":image})
        env.execute(parse('{"kind":"triple_click","args":{"x":10,"y":20},"modifiers":["shift"]}',image))
        self.assertEqual([call.args[0] for call in desktop.step.call_args_list],
                         ["pyautogui.keyDown('shift')","pyautogui.tripleClick(10,20)","pyautogui.keyUp('shift')"])

    def test_wire_uses_full_resolution_and_uniform_settings(self):
        sdk=Mock()
        sdk.chat.completions.create.return_value=SimpleNamespace(usage=SimpleNamespace(prompt_tokens=120,completion_tokens=30),
            choices=[SimpleNamespace(finish_reason="stop",message=SimpleNamespace(content=CLICK))])
        model=OpenCUAClient(base_url="http://localhost",api_key="offline",client=sdk)
        image=png("white")
        for role in ("converter","planner","solver","monitor","critic","repair"):
            model.complete(role,{"task":"green"},[("screen",image)])
            body=sdk.chat.completions.create.call_args.kwargs
            self.assertEqual(body["max_tokens"],8192)
            self.assertEqual(body["reasoning_effort"],"low")
            photo=body["messages"][1]["content"][-1]["image_url"]
            self.assertEqual(base64.b64decode(photo["url"].split(",")[1]),image)
            self.assertEqual(photo.get("detail"),None if role=="solver" else "high")

    def test_learning_cycle_really_evaluates_and_publishes_changed_graph(self):
        parent=Graph()
        child=replace(parent,begin=("converter","solver"))
        with TemporaryDirectory() as tmp:
            counter=0
            def trial(tid,graph,split):
                nonlocal counter
                counter+=1
                trace=Trace(Path(tmp)/str(counter))
                run("make green",Desktop(),Model(),graph=graph,trace=trace,task_id=tid,split=split,case_version="fixture-v1")
                return Trial.from_run(trace.directory,{"run_id":trace.run_id,"task_id":tid,"score":1})
            training=[trial("train",parent,"train")]
            result=evolve(parent,training,["validation"],Model(child=child),png("white"),
                          lambda tid,g:trial(tid,g,"validation"),Path(tmp)/"cycle")
            self.assertTrue(result["approved"])
            self.assertEqual(result["tokens"],[840,720])
            self.assertEqual(Graph.load(Path(tmp)/"cycle/approved.json"),child)
            with self.assertRaises(FileExistsError):
                evolve(parent,training,["validation"],Model(child=child),png("white"),None,Path(tmp)/"cycle")
            with self.assertRaises(ValueError):
                evolve(parent,training,["train"],Model(child=child),png("white"),None,Path(tmp)/"overlap")

    def test_independent_package_imports_and_quality_priority(self):
        for file in (Path(__file__).parents[1]/"src/sage3").glob("*.py"):
            tree=ast.parse(file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node,ast.ImportFrom):
                    self.assertNotIn((node.module or "").split(".")[0],("sage","sage2"))
                elif isinstance(node,ast.Import):
                    self.assertTrue(all(n.name.split(".")[0] not in ("sage","sage2") for n in node.names))
        parent=Graph()
        child=replace(parent,begin=("converter","solver"))
        def row(graph,score,tokens):
            return Trial("v","validation",graph.identity,"same",score,tokens,(("begin",graph.begin),),{})
        self.assertTrue(assess(parent,child,["t"],[row(parent,0,100)],[row(child,1,200)])["approved"])
        self.assertFalse(assess(parent,child,["t"],[row(parent,1,100)],[row(child,0,1)])["approved"])

    def test_official_adapter_dispatches_and_grades_through_public_api(self):
        with TemporaryDirectory() as tmp:
            desktop=native_desktop(png("green"))
            desktop.evaluate.return_value=1.0
            grade=run_osworld(desktop,{"id":"fixture","instruction":"green"},Model(),trace=Trace(Path(tmp)/"run"))
            self.assertEqual(grade["score"],1)
            self.assertEqual(desktop.step.call_args_list[0].args,("pyautogui.click(100,100)",))
            self.assertEqual(desktop.step.call_args_list[-1].args,("DONE",))

    def test_critic_can_request_one_specific_original_frame(self):
        model=Model()
        original=model.complete
        selected=[]
        def inspect(role,state,images):
            if role=="critic" and state.get("phase")=="criteria":
                return original(role,state,images)
            if role=="critic" and not selected:
                selected.append(state["available_frames"][0])
                return Reply(json.dumps({"inspect":selected[0]}),100,20)
            if role=="critic":
                self.assertEqual(len(images),2)
                self.assertEqual(images[0][1],png("white"))
                self.assertEqual(images[1][1],png("green"))
            return original(role,state,images)
        model.complete=inspect
        result=run("make green",Desktop(),model)
        self.assertEqual(result.status,"verified")
        self.assertEqual(result.role_calls["critic"],3)

    @unittest.skipUnless(os.environ.get("SAGE_TEST_CHROMIUM"),"requires installed Chromium")
    def test_new_five_role_loop_executes_real_browser_action(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ["SAGE_TEST_CHROMIUM"],headless=True)
            try:
                page=browser.new_page(viewport={"width":640,"height":360})
                page.set_content('<body style="background:white"><button style="position:absolute;left:50px;top:50px;width:150px;height:100px" onclick="document.body.style.background=\'lime\'">Go</button></body>')
                class Browser:
                    def observe(self):
                        return page.screenshot()
                    def execute(self,action):
                        page.mouse.click(action.args["x"],action.args["y"])
                model=Model()
                result=run("make green",Browser(),model)
                self.assertEqual(result.status,"verified")
                self.assertEqual(set(result.role_calls),{"converter","planner","solver","monitor","critic"})
                with Image.open(BytesIO(page.screenshot())) as image:
                    self.assertEqual(image.convert("RGB").getpixel((500,300)),(0,255,0))
            finally:
                browser.close()


if __name__=="__main__":
    unittest.main()
