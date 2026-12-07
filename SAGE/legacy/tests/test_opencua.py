import base64
from io import BytesIO
from types import SimpleNamespace
import unittest

from PIL import Image

from sage.opencua import OpenCUAClient, parse_action


def screenshot(width=112, height=84):
    stream = BytesIO()
    Image.new("RGB", (width, height), "white").save(stream, "PNG")
    return stream.getvalue()


class ActionTests(unittest.TestCase):
    def setUp(self):
        self.frame = screenshot()

    def parsed(self, text):
        return parse_action(text, self.frame)

    def test_click_from_official_grounding_format(self):
        frame = screenshot(224, 168)
        reply = "## Action:\nClick the center button.\n```python\npyautogui.click(x=56, y=42)\n```"
        result = parse_action(reply, frame, max_image_pixels=112 * 84)
        self.assertEqual((result.kind, result.args), ("click", {"x": 112, "y": 84}))

    def test_standalone_pyautogui_import_in_real_wps_click_replies(self):
        frame = screenshot(1920, 1080)
        for call in ("pyautogui.click(675, 329)", "pyautogui.click(x=478, y=230)"):
            reply = f"```python\r\nimport pyautogui\r\n{call}\r\n```"
            self.assertEqual(parse_action(reply, frame), parse_action(call, frame))

    def test_import_cannot_hide_extra_code_or_actions(self):
        for body in (
            "import os\npyautogui.click(1, 2)",
            "import pyautogui, os\npyautogui.click(1, 2)",
            "import pyautogui as p\np.click(1, 2)",
            "from pyautogui import click\nclick(1, 2)",
            "import pyautogui; pyautogui.click(1, 2)",
            "import pyautogui\nimport os\npyautogui.click(1, 2)",
            "import pyautogui\n# model's plan\npyautogui.click(1, 2)\npyautogui.press('esc')",
            "import pyautogui\npyautogui.write(__import__('os').getcwd())",
        ):
            with self.subTest(body=body), self.assertRaises(ValueError):
                self.parsed(body)

    def test_scroll_preserves_count_position_and_direction(self):
        result = self.parsed("pyautogui.scroll(-3, 10, 20)")
        self.assertEqual((result.kind, result.args), ("scroll", {"dx": 0, "dy": 360, "x": 10, "y": 20}))
        self.assertEqual(self.parsed("pyautogui.hscroll(2)").args, {"dx": 240, "dy": 0})
        self.assertEqual(self.parsed('pyautogui.click(12, 9, button="right")').kind, "right_click")
        self.assertEqual(self.parsed("pyautogui.click(12, 9, clicks=2)").kind, "double_click")

    def test_drag_and_keyboard(self):
        result = self.parsed("pyautogui.moveTo(20, 30)\npyautogui.dragTo(x=10,y=12)")
        self.assertEqual((result.kind, result.args), ("drag", {"x": 20,"y": 30, "to_x": 10,"to_y": 12}))
        self.assertEqual(self.parsed("pyautogui.hotkey('ctrl','a')").args["keys"], ["ctrl","a"])
        self.assertEqual(self.parsed('pyautogui.write("文本")').args["text"], "文本")
        self.assertEqual(self.parsed('pyautogui.press("enter")').args["key"], "enter")

    def test_completion_preserves_answer(self):
        result = self.parsed('computer.terminate(status="success", answer="a\\nb，fail")')
        self.assertEqual((result.kind, result.args), ("done", {"answer": "a\nb，fail"}))
        self.assertEqual(self.parsed('computer.terminate("failure")').kind, "fail")
        self.assertEqual(self.parsed("computer.wait()").kind, "wait")

    def test_invalid_literals_extra_calls_and_ambiguous_coordinates(self):
        for text in (
            "pyautogui.click(112,20)", "pyautogui.click(.5,.5)", "pyautogui.click(0,True)",
            "pyautogui.click(1,1,x=0)", "pyautogui.click(x=0,x=3,y=7)",
            "pyautogui.write(__import__('os').getcwd())", "pyautogui.click(**options)",
            "pyautogui.scroll(2,x=7)", "pyautogui.dragTo(1,2)",
            "pyautogui.press('enter'); computer.terminate('success')",
            "```python\ncomputer.wait()\n```\n```python\ncomputer.wait()\n```",
            "```python\ncomputer.wait()", "computer.terminate('unsure')",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.parsed(text)


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.choice = SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content="computer.wait()"))
        self.response = SimpleNamespace(usage=SimpleNamespace(prompt_tokens=29, completion_tokens=5),
                                        choices=[self.choice])

        def create(**request):
            self.calls.append(request)
            return self.response

        sdk = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        self.model = OpenCUAClient(base_url="http://localhost:8000/v1", api_key="EMPTY", model="opencua-7b",
                                   max_image_pixels=112*84, client=sdk)

    def test_one_grid_aligned_image_and_token_usage(self):
        frame = screenshot(225, 169)
        reply = self.model.predict("Click the button", frame, "Last click had no effect", max_tokens=48)
        self.assertEqual((reply.usage.input_tokens, reply.usage.output_tokens), (29, 5))
        self.assertEqual(self.model.action(reply.text, frame).kind, "wait")
        request, = self.calls
        self.assertEqual((request["model"], request["temperature"], request["max_tokens"]), ("opencua-7b", 0, 48))
        system, user = request["messages"]
        self.assertEqual(system["role"], "system")
        img, text = user["content"]
        png = base64.b64decode(img["image_url"]["url"].split(",", 1)[1])
        with Image.open(BytesIO(png)) as resized:
            self.assertEqual(resized.size, (112, 84))
        self.assertIn("Last click had no effect", text["text"])

    def test_review_and_missing_usage(self):
        self.response.usage = None
        self.choice.message.content = "Evidence missing"
        reply = self.model.review("Review completion", screenshot(), max_tokens=28)
        self.assertIsNone(reply.usage.input_tokens)
        self.assertIsNone(reply.usage.output_tokens)
        self.assertEqual(reply.text, "Evidence missing")

    def test_explicit_evidence_is_labeled_and_ordered(self):
        self.model.review_evidence("Review both", screenshot(84, 84), screenshot(112, 56), max_tokens=28)
        request, = self.calls
        earlier, prior_img, current_label, current_img, prompt = request["messages"][1]["content"]
        self.assertIn("Earlier", earlier["text"])
        self.assertIn("Current", current_label["text"])
        sizes = []
        for item in (prior_img, current_img):
            png = base64.b64decode(item["image_url"]["url"].split(",", 1)[1])
            with Image.open(BytesIO(png)) as frame:
                sizes.append(frame.size)
        self.assertEqual(sizes, [(112, 56), (84, 84)])
        self.assertEqual(prompt["text"], "Review both")

    def test_truncation_cannot_dispatch_but_still_counts_tokens(self):
        self.choice.finish_reason = "length"
        reply = self.model.predict("Act", screenshot(), "", max_tokens=5)
        self.assertEqual(reply.usage.output_tokens, 5)
        with self.assertRaises(ValueError):
            self.model.action(reply.text, screenshot())
