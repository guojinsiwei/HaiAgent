import ast
from .gui_normalize import validate_actions, normalize_response, ALLOWED

def click_points(actions, screen_size):
    """Read native, already projected absolute coordinates; no model-generated metadata."""
    points=[]
    if actions in (["WAIT"],["DONE"],["FAIL"]):return points
    for code in actions:
        for node in ast.walk(ast.parse(code)):
            if not isinstance(node,ast.Call) or not isinstance(node.func,ast.Attribute):continue
            if not isinstance(node.func.value,ast.Name) or node.func.value.id!='pyautogui':continue
            if node.func.attr not in {'click','doubleClick','tripleClick','rightClick','middleClick'}:continue
            values={k.arg:ast.literal_eval(k.value) for k in node.keywords}
            for name,arg in zip(('x','y'),node.args):values[name]=ast.literal_eval(arg)
            x,y=values.get('x'),values.get('y')
            if isinstance(x,(int,float)) and isinstance(y,(int,float)) and 0<=x<screen_size[0] and 0<=y<screen_size[1]:
                points.append({'x':x/screen_size[0],'y':y/screen_size[1],'gesture':node.func.attr})
    return points[-8:]


def is_observation_only(actions):
    """Conservative: clicks, typing, hotkeys and drags may mutate state."""
    if actions==['WAIT']:return True
    for code in actions:
        for node in ast.walk(ast.parse(code)):
            if isinstance(node,ast.Call):
                if not (isinstance(node.func,ast.Attribute) and isinstance(node.func.value,ast.Name)
                        and node.func.value.id=='pyautogui' and node.func.attr in
                        {'sleep','scroll','hscroll','vscroll','moveTo','moveRel'}):return False
    return bool(actions) and actions not in (['DONE'],['FAIL'])

def has_inspection_action(actions):
    """Waiting/imports/clipboard writes alone cannot witness a GUI check."""
    if actions in (['WAIT'],['DONE'],['FAIL']):return False
    for code in actions:
        for node in ast.walk(ast.parse(code)):
            if (isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute)
                and isinstance(node.func.value,ast.Name) and node.func.value.id=='pyautogui'
                and node.func.attr in ALLOWED-{'sleep'}):return True
    return False
