import sys
from pathlib import Path
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from additive.cua_lite import desktop_actions


class CUABridgeTests(unittest.TestCase):
    def test_zero_and_pixel_projection(self):
        a,_=desktop_actions('pyautogui.click(0,540)',(1920,1080))
        self.assertEqual(a,[dict(action='click',coordinate=[0,500],button='left',clicks=1)])

    def test_unicode_clipboard(self):
        _,clip=desktop_actions("pyperclip.copy('中文')",(1920,1080))
        a,_=desktop_actions("pyautogui.hotkey('ctrl','v')",(1920,1080),clip)
        self.assertEqual(a,[dict(action='type',text='中文')])

    def test_press_sequence_remains_sequence(self):
        a,_=desktop_actions("pyautogui.press(['a','enter'],presses=2)",(1920,1080))
        self.assertEqual(a,[dict(action='key',keys=[k]) for k in ['a','enter','a','enter']])

    def test_programs_rejected(self):
        with self.assertRaises(Exception):desktop_actions("__import__('os').system('echo bad')",(1920,1080))


if __name__=='__main__':unittest.main()
