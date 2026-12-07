"""Screenshot-only ACI shared by the two upstream controllers.

Official controllers keep their role prompts/control flow. Described GUI targets
are localized by the same metered GLM, replacing platform-specific accessibility
and third-party grounding backends. All returned operations are literal GUI calls.
"""
import ast
import base64
import io
import json
import math
from PIL import Image
from . import transport

def agent_action(function):
    function.is_agent_action = True
    return function

def safe_call(agent, code):
    tree = ast.parse(code)
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.Expr):
        raise ValueError('Expected one literal agent action')
    call = tree.body[0].value
    if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
        raise ValueError('Expected direct agent method')
    if not isinstance(call.func.value, ast.Name) or call.func.value.id != 'agent':
        raise ValueError('Only agent methods are available')
    fn = getattr(agent, call.func.attr, None)
    if not callable(fn) or not getattr(fn, 'is_agent_action', False):
        raise ValueError('Unknown GUI method')
    if any(k.arg is None for k in call.keywords):
        raise ValueError('Keyword expansion rejected')
    return fn(*[ast.literal_eval(x) for x in call.args], **{k.arg:ast.literal_eval(k.value) for k in call.keywords})

class ACI:
    def __init__(self):
        self.notes, self.clipboard, self.nodes = [], '', []
        self.index_out_of_range_flag = False
        self.env = None
        self.screen = None
        self.grounding_cache = {}
        self.instruction = ''

    def assign_screenshot(self, obs):
        if self.screen != obs['screenshot']:
            self.grounding_cache = {}
        self.screen = obs['screenshot']
        with Image.open(io.BytesIO(self.screen)) as image:
            self.size = image.size

    def set_task_instruction(self, instruction):
        self.instruction = instruction

    def get_active_apps(self, obs):
        return ['See current screenshot']

    def get_top_app(self, obs=None):
        return 'See current screenshot'

    def linearize_and_annotate_tree(self, obs, **kwargs):
        self.assign_screenshot(obs)
        return 'Screenshot-only evaluation: no accessibility tree or element IDs. Use visible target descriptions in the supplied action methods.'

    def _point(self, target):
        if not isinstance(target, str) or not target.strip():
            raise ValueError('Target must describe a visible UI element')
        if target in self.grounding_cache:
            return self.grounding_cache[target]
        session = transport.CURRENT
        response = session.call('grounding', [dict(role='system', content='Locate the described UI target in the screenshot. Return JSON {"visible":true,"x":0.5,"y":0.5}. x/y are fractions of the full screenshot. If the target is not visible return {"visible":false}. No guessed offscreen coordinates.'),
            dict(role='user',content=[dict(type='text',text=target), dict(type='image_url',image_url=dict(url='data:image/png;base64,'+base64.b64encode(self.screen).decode()))])], 1024)
        data = json.loads(response.strip().removeprefix('```json').removesuffix('```'))
        if data.get('visible') is not True:
            raise ValueError('Grounding target not visible')
        x,y = data['x'], data['y']
        if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not 0<=v<=1 for v in (x,y)):
            raise ValueError('Invalid full-screen coordinates')
        point = (min(self.size[0]-1, round(x*self.size[0])), min(self.size[1]-1, round(y*self.size[1])))
        self.grounding_cache[target] = point
        return point

    @agent_action
    def click(self, target: str, num_clicks: int=1, button_type: str='left'):
        """Click the described visible target. Use a detailed textual description, never an element ID. num_clicks 1 or 2; button_type left or right (Android left only)."""
        if num_clicks not in (1,2) or button_type not in ('left','right'):
            raise ValueError('Invalid click')
        x,y = self._point(target)
        return f'pyautogui.click({x}, {y}, clicks={num_clicks}, button={button_type!r})'

    @agent_action
    def type(self, text: str, target: str=None, overwrite: bool=False, enter: bool=False):
        """Type exact text into current focus or a described visible target. overwrite selects all existing text; enter submits."""
        if not isinstance(text,str) or len(text)>20000:
            raise ValueError('Invalid text')
        actions = [self.click(target)] if target else []
        if overwrite:
            actions.append("pyautogui.hotkey('ctrl', 'a')")
        actions += [f'pyperclip.copy({text!r})', "pyautogui.hotkey('ctrl', 'v')"]
        if enter:
            actions.append("pyautogui.press('enter')")
        return '\n'.join(actions)

    @agent_action
    def hotkey(self, keys: list[str]):
        """Press a key combination, e.g. ['ctrl','s']. On Android only ctrl+a, ctrl+v, alt+left are supported."""
        if not isinstance(keys,(list,tuple)) or not 1<=len(keys)<=4 or not all(isinstance(x,str) for x in keys):
            raise ValueError('Invalid hotkey')
        return 'pyautogui.hotkey('+', '.join(repr(x) for x in keys)+')'

    @agent_action
    def press_key(self, key: str):
        """Press one key. Android supports enter, escape (back), home."""
        return f'pyautogui.press({key!r})'

    @agent_action
    def scroll(self, direction: str, clicks: int=3):
        """Scroll the visible page up, down, left or right; clicks is 1..10."""
        if direction not in ('up','down','left','right') or not isinstance(clicks,int) or not 1<=clicks<=10:
            raise ValueError('Invalid scroll')
        fn = 'hscroll' if direction in ('left','right') else 'scroll'
        sign = 1 if direction in ('up','right') else -1
        return f'pyautogui.{fn}({sign*clicks})'

    @agent_action
    def save_to_knowledge(self, text: list[str]):
        """Keep observed task-local facts in the text buffer."""
        if not isinstance(text,list) or not all(isinstance(x,str) for x in text):
            raise ValueError('Expected text list')
        self.notes.extend(text)
        return 'time.sleep(0.1)'

    @agent_action
    def wait(self, seconds: float=1):
        """Wait 0..10 seconds for visible loading or animation."""
        if not isinstance(seconds,(int,float)) or not 0<=seconds<=10:
            raise ValueError('Invalid wait')
        return f'time.sleep({seconds})'

    @agent_action
    def done(self):
        """Declare the assigned task/subtask complete based on current observation."""
        return 'DONE'

    @agent_action
    def fail(self):
        """Declare the assigned task/subtask unachievable under current constraints."""
        return 'FAIL'
