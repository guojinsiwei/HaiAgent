import os
import unittest
from io import BytesIO
from urllib.parse import quote
from unittest.mock import Mock

from PIL import Image

from sage.environments import BrowserEnvironment, OSWorldEnvironment
from sage.types import Action


def screen(color):
    data = BytesIO()
    Image.new("RGB", (240, 180), color).save(data, format="PNG")
    return data.getvalue()


class DesktopAdapterTests(unittest.TestCase):
    def setUp(self):
        self.desktop = Mock(action_space="computer_13")
        self.after = screen("green")
        self.desktop.step.return_value = ({"screenshot": self.after}, 0, False, {})
        self.env = OSWorldEnvironment(self.desktop, {"screenshot": screen("white")})

    def test_gesture_maps_both_points_and_returns_new_screen(self):
        self.env.execute(Action("drag", {"x": 10, "y": 20, "to_x": 180, "to_y": 60}))
        self.assertEqual([c.args[0] for c in self.desktop.step.call_args_list], [
            {"action_type": "MOVE_TO", "parameters": {"x": 10, "y": 20}},
            {"action_type": "DRAG_TO", "parameters": {"x": 180, "y": 60}},
        ])
        self.assertEqual(self.env.observe(), self.after)

    def test_bad_destination_rejected_before_first_input(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            self.env.execute(Action("drag", {"x": 10, "y": 20, "to_x": 240, "to_y": 70}))
        self.desktop.step.assert_not_called()

    def test_verifier_observes_new_desktop_frame_without_sending_an_action(self):
        self.desktop.controller.get_screenshot.return_value = self.after
        self.assertNotEqual(self.env.observe(), self.after)
        self.assertEqual(self.env.observe(), self.after)
        self.desktop.controller.get_screenshot.assert_called_once_with()
        self.desktop.step.assert_not_called()

    def test_desktop_scroll_direction_and_keys(self):
        self.env.execute(Action("scroll", {"dx": 0, "dy": 240}))
        self.desktop.step.assert_called_with({"action_type": "SCROLL", "parameters": {"dx": 0, "dy": -2}})
        self.env.execute(Action("hotkey", {"keys": ["Control", "ArrowLeft"]}))
        self.desktop.step.assert_called_with({"action_type": "HOTKEY", "parameters": {"keys": ["ctrl", "left"]}})

    def test_desktop_reports_unicode_limitation(self):
        with self.assertRaisesRegex(ValueError, "ASCII"):
            self.env.execute(Action("type", {"text": "北京"}))
        self.desktop.step.assert_not_called()


class BrowserTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("SAGE_TEST_CHROMIUM"),
                         "Set SAGE_TEST_CHROMIUM to a Chromium executable for browser integration")
    def test_real_chromium_click_text_hotkey_and_screenshot(self):
        html = """<!DOCTYPE html><meta charset="utf-8">
          <style>body {background: white} input {position:fixed;left:10px;top:10px}</style>
          <input onkeydown="if(event.key==='Enter' && this.value==='通过')
                          document.body.style.background='lime';">"""
        with BrowserEnvironment("data:text/html;charset=utf-8," + quote(html),
                                width=240, height=180, executable_path=os.environ["SAGE_TEST_CHROMIUM"]) as env:
            env.execute(Action("click", {"x": 40, "y": 20}))
            env.execute(Action("type", {"text": "initial text"}))
            env.execute(Action("hotkey", {"keys": ["ctrl", "a"]}))
            env.execute(Action("type", {"text": "通过"}))
            env.execute(Action("press", {"key": "enter"}))
            with Image.open(BytesIO(env.observe())) as png:
                self.assertEqual(png.size, (240, 180))
                self.assertEqual(png.convert("RGB").getpixel((100, 100)), (0, 255, 0))


if __name__ == "__main__":
    unittest.main()
