import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'yz_source'))
from python.miniwob_adapter import CoordinateActions
class CoordinateTests(unittest.TestCase):
    def test_scaling_and_text_are_literal(self):
        m=CoordinateActions(1.5)
        self.assertIn('100.0,50.0',m.translate('pyautogui.click(150,75)'))
        self.assertIn('insert_text',m.translate('pyautogui.write("hello")'))
        self.assertIn("'Control+a'",m.translate('pyautogui.hotkey("ctrl","a")'))
    def test_no_dom_or_arbitrary_code(self):
        for code in ['page.locator("button").click()','__import__("os").system("id")','pyautogui.click(secret,2)']:
            with self.assertRaises((ValueError,SyntaxError)):CoordinateActions().translate(code)
    def test_relative_cursor_and_clipboard_is_local(self):
        m=CoordinateActions(1);m.translate('pyautogui.moveTo(10,20)')
        self.assertIn('15.0,18.0',m.translate('pyautogui.moveRel(5,-2)'))
        code=m.translate('pyperclip.copy("test")\npyautogui.hotkey("ctrl","v")')
        self.assertEqual(code,"page.keyboard.insert_text('test')")
        self.assertEqual(CoordinateActions().clipboard,'')
if __name__=='__main__':unittest.main()
