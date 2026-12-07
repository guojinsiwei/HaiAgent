import base64
from dataclasses import asdict, replace
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from sage.agent import Limits
from sage2 import PROFILE, OpenCUAClient, run
from test_agent import Screens, Script, YES
from test_opencua import screenshot


class SharedBudgetTests(TestCase):
    def setUp(self):
        self.sdk = Mock()
        self.create = self.sdk.chat.completions.create
        self.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content="computer.wait()"))],
            usage=SimpleNamespace(prompt_tokens=101, completion_tokens=20))
        self.model = OpenCUAClient(base_url="http://localhost", api_key="offline", client=self.sdk)
        self.png = screenshot(1920, 1080)

    def test_all_roles_send_osworld_generation_settings_and_original_images(self):
        self.model.predict("task", self.png, "context", max_tokens=8192)
        self.model.review("plan", self.png, max_tokens=8192)
        self.model.review_evidence("verify", self.png, self.png, max_tokens=8192)
        for call, image_count, detail in zip(self.create.call_args_list, [1, 1, 2], [None, "high", "high"]):
            body = dict(call.kwargs)
            items = body.pop("messages")[1]["content"]
            self.assertEqual(body, dict(model="glm-5.3-flash", temperature=0,
                                        reasoning_effort="low", max_tokens=8192))
            photos = [p["image_url"] for p in items if p["type"] == "image_url"]
            self.assertEqual(len(photos), image_count)
            for img in photos:
                self.assertEqual(set(img), {"url"} if detail is None else {"url", "detail"})
                self.assertEqual(img.get("detail"), detail)
                self.assertEqual(base64.b64decode(img["url"].split(",", 1)[1]), self.png)
        with self.assertRaises(ValueError):
            self.model.predict("task", self.png, "context", max_tokens=256)
        self.assertEqual(self.create.call_count, 3)

    def test_native_coordinates_include_last_pixel_and_do_not_scale_drag_or_scroll(self):
        self.assertEqual(self.model.action("pyautogui.click(1919,1079)", self.png).args, {"x":1919,"y":1079})
        drag = self.model.action("pyautogui.moveTo(1,2)\npyautogui.dragTo(1919,1079)", self.png)
        self.assertEqual(drag.args, {"x":1, "y":2, "to_x":1919, "to_y":1079})
        self.assertEqual(self.model.action("pyautogui.scroll(-1,1539,999)", self.png).args,
                         {"dx":0, "dy":120, "x":1539, "y":999})
        self.assertEqual(self.model.action("pyautogui.click(10,10)\npyautogui.press('a')", self.png).args,
                         {"x": 10, "y": 10})
        for value in ["pyautogui.click(1920,1080)", "pyautogui.click(10,10)\nopen('secret')"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.model.action(value, self.png)

    def test_outer_decision_limit_applies_before_querying_an_extra_solver(self):
        profile = replace(PROFILE, max_decisions=2)
        result = run("finish", Screens("red"), Script(["click", "click", "done"], [YES]), profile=profile)
        self.assertEqual((result.status, result.actions, result.calls), ("action_limit", 2, 2))
        result = run("finish", Screens("red"), Script(["invalid", "click", "done"], [YES]), profile=profile)
        self.assertEqual((result.status, result.actions, result.calls), ("verified", 1, 4))

    def test_live_controller_supplies_shared_cap_to_solver_planner_and_verifier(self):
        calls = []
        def reply(**body):
            calls.append(body)
            answer = ["pyautogui.click(2,2)", "pyautogui.click(2,2)", "check the top bar",
                      'computer.terminate(status="success",answer="ok")', YES][len(calls)-1]
            return SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop",
                                   message=SimpleNamespace(content=answer))],
                                   usage=SimpleNamespace(prompt_tokens=10000, completion_tokens=20))
        self.create.side_effect = reply
        result = run("finish", Screens("red"), self.model)
        self.assertEqual((result.status, result.calls, result.tokens), ("verified", 5, 50100))
        self.assertEqual([c["max_tokens"] for c in calls], [8192]*5)
        self.assertEqual((Limits().solver_tokens, Limits().review_tokens), (256, 160))

    def test_real_format_variants_and_drag_timing(self):
        cases = [
            ("Let me select it.\npyautogui.click(20,30)", "click"),
            ('```json\n{"kind":"click","args":{"x":20,"y":30}}\n```', "click"),
            ('```json\n{"action_type":"scroll","parameters":{"direction":"down","point":[20,30],"magnitude_pixels":"600","bbox":[0,0,100,100]}}\n```', "scroll"),
            ("```python\nimport pyautogui, time\npyautogui.click(20,30)\ntime.sleep(3)\n```", "click"),
            ("pyautogui.moveTo(20,30); pyautogui.dragTo(40,50,duration=0.8)", "drag"),
            ("pyautogui.write('vase.png', interval=0.05)\npyautogui.press('enter')", "type"),
            ("```python\npyautogui.click(20,30)\n```\nThen type.\n```python\npyautogui.write('name')\n```", "click"),
        ]
        for text, kind in cases:
            with self.subTest(text=text):
                self.assertEqual(self.model.action(text,self.png).kind,kind)
        for text in ("pyautogui.click(20,30)\n__import__('os').system('x')",
                     "pyautogui.click(20,30)\npyautogui.click(9999,0)",
                     "pyautogui.write(str(123))", "pyautogui.moveTo(1,2)\npyautogui.dragTo(3,4,duration=-1)",
                     "```python\npyautogui.click(20,30)", "pyautogui is not defined"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.model.action(text,self.png)

    def test_loop_guard_replans_before_dispatch_and_allows_a_different_action(self):
        class Routes(Script):
            def action(self, text, screenshot):
                from sage.types import Action
                if text == "other":
                    return Action("click", {"x": 50, "y": 40})
                return super().action(text,screenshot)
        env = Screens("red")
        model = Routes(["click"]*4+["other","done"], ["look at toolbar", "use menu", YES])
        result = run("finish",env,model)
        self.assertEqual(result.status,"verified")
        self.assertEqual(len(env.actions),4)
        self.assertEqual(env.actions[-1].args, {"x":50,"y":40})
        self.assertTrue(any("Repeated action blocked" in str(context) for _,context in model.requests))

    def test_guard_detects_alternating_views_and_preserves_changing_screens(self):
        from sage2 import _Episode
        from sage.learning import Policy
        from sage.types import Action
        model = Script([], ["use a different control"])
        episode = _Episode("finish",Screens("red"),model,Policy(),PROFILE,None)
        red, green = Screens("red","green").images
        click = Action("click",{"x":3,"y":4})
        other = Action("click",{"x":50,"y":40})
        for _ in range(3):
            episode.action_views.append((asdict(click),red))
            episode.action_views.append((asdict(other),green))
        episode.check_repetition(click,green)
        with self.assertRaises(ValueError):
            episode.check_repetition(click,red)
