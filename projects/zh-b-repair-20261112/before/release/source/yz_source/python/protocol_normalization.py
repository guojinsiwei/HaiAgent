"""Lossless syntax adaptation only; downstream schemas and GUI gates still apply."""
import ast
import copy
import json


def decode_object(text):
    if not isinstance(text, str):
        raise ValueError('JSON response must be text')
    text = text.strip()
    if text.startswith('```') and text.endswith('```'):
        head, sep, body = text.partition('\n')
        if not sep or head.lower() not in ('```', '```json'):
            raise ValueError('unsupported JSON fence')
        text = body[:-3].strip()
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('duplicate JSON field: ' + key)
            result[key] = value
        return result
    value = json.loads(text, object_pairs_hook=pairs,
                       parse_constant=lambda value: (_ for _ in ()).throw(ValueError('nonfinite JSON')))
    if not isinstance(value, dict):
        raise ValueError('model must return a JSON object')
    return value


def normalize_plan(value):
    result = copy.deepcopy(value)
    if not isinstance(result, dict):
        raise ValueError('plan must be an object')
    if 'hypo' in result:
        if 'hypothesis' in result and result['hypothesis'] != result['hypo']:
            raise ValueError('conflicting hypo/hypothesis')
        result['hypothesis'] = result.pop('hypo')
    steps = result.get('steps')
    if isinstance(steps, list):
        # Preserve every object field, including conditions/uncertainties. Never
        # invent a route or discard steps to satisfy an arbitrary step quota.
        result['steps'] = [json.dumps(step, ensure_ascii=False, sort_keys=True, allow_nan=False)
                           if isinstance(step, dict) else step for step in steps]
    return result


def normalize_gui_aliases(code):
    """Lower literal mouse aliases; never evaluate or split generated programs."""
    stripped=code.strip()
    if stripped.startswith('```') and stripped.endswith('```'):
        head,sep,body=stripped.partition('\n')
        if sep and head in ('```python','```py','```code','```'):
            code=body[:-3].strip()
    tree = ast.parse(code.strip(), mode='exec')
    changed = False
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name) and node.func.value.id == 'pyautogui'):
            continue
        button = {'rightClick': 'right', 'leftClick': 'left', 'middleClick': 'middle'}.get(node.func.attr)
        if button:
            # Alias signature is x,y,interval,duration; click adds clicks/button.
            if len(node.args) > 2:
                if len(node.args) > 4:
                    raise ValueError('too many mouse alias arguments')
                for name, arg in zip(('interval', 'duration'), node.args[2:]):
                    if any(k.arg == name for k in node.keywords):
                        raise ValueError('duplicate mouse alias argument')
                    node.keywords.append(ast.keyword(arg=name, value=arg))
                node.args = node.args[:2]
            existing = [k for k in node.keywords if k.arg == 'button']
            if existing and (len(existing) != 1 or ast.literal_eval(existing[0].value) != button):
                raise ValueError('conflicting mouse button')
            if not existing:
                node.keywords.append(ast.keyword(arg='button', value=ast.Constant(button)))
            node.func.attr = 'click'
            changed = True
        elif node.func.attr == 'tripleClick':
            if len(node.args) > 2 or any(k.arg == 'clicks' for k in node.keywords):
                raise ValueError('ambiguous tripleClick parameters')
            node.func.attr = 'click'
            node.keywords.append(ast.keyword(arg='clicks', value=ast.Constant(3)))
            changed = True
        elif node.func.attr == 'typewrite':
            node.func.attr = 'write'
            changed = True
        if node.func.attr in ('press','hotkey'):
            targets=(list(node.args) if node.func.attr=='hotkey' else list(node.args[:1]))
            targets += [k.value for k in node.keywords if node.func.attr=='press' and k.arg=='keys']
            for target in targets:
                leaves=target.elts if isinstance(target,(ast.List,ast.Tuple)) else [target]
                for leaf in leaves:
                    if isinstance(leaf,ast.Constant) and isinstance(leaf.value,str):
                        replacement=normalize_key(leaf.value)
                        if replacement!=leaf.value:leaf.value=replacement;changed=True
    return ast.unparse(ast.fix_missing_locations(tree)) if changed else code


def _take(fields, names, default=None):
    present = [fields.pop(name) for name in names if name in fields]
    if not present:
        return default
    if any(type(v) is not type(present[0]) or v != present[0] for v in present[1:]):
        raise ValueError('conflicting aliases: ' + '/'.join(names))
    return present[0]


def normalize_key(key):
    if not isinstance(key, str) or not key:
        raise ValueError('keyboard key must be nonempty text')
    aliases = {'control':'ctrl', 'escape':'esc', 'return':'enter', 'page_up':'pageup',
               'page_down':'pagedown', 'pgup':'pageup', 'pgdn':'pagedown',
               'control_l':'ctrlleft', 'control_r':'ctrlright', 'alt_l':'altleft',
               'alt_r':'altright', 'shift_l':'shiftleft', 'shift_r':'shiftright',
               'super_l':'winleft', 'super_r':'winright', 'spacebar':'space', 'plus':'+'}
    return aliases.get(key.lower(), key.lower() if len(key)>1 else key)


def _call(method, fields=None, args=()):
    fields = fields or {}
    if any(not isinstance(k, str) or not k.isidentifier() for k in fields):
        raise ValueError('GUI argument names must be identifiers')
    return 'pyautogui.' + method + '(' + ', '.join(
        [repr(v) for v in args] + [k+'='+repr(v) for k,v in fields.items()]) + ')'


def normalize_typed_action(answer):
    """Convert explicit pixel/action schemas, never infer hidden GUI intentions.

    computer_13 action_type/parameters and our minimal type/action envelopes
    converge here. Gemini/UI-TARS normalized coordinates need a separate explicit
    coordinate contract; their 0..1000 values are never silently rescaled.
    """
    result = copy.deepcopy(answer)
    action = result.get('action')
    if action is None and 'action_type' in result:
        action = copy.deepcopy(result)
    if not isinstance(action, dict):
        raise ValueError('action must be an object')
    fields = copy.deepcopy(action)
    kind = _take(fields, ('type','action_type'))
    if not isinstance(kind,str):raise ValueError('action type must be text')
    parameters = fields.pop('parameters', {})
    if not isinstance(parameters,dict):raise ValueError('action parameters must be an object')
    for k,v in parameters.items():
        if k in fields and (type(fields[k]) is not type(v) or fields[k]!=v):
            raise ValueError('conflicting action parameter: '+k)
        fields[k]=v
    # Non-executable annotations remain in raw audit output, outside dispatch.
    for name in ('reason','description'):
        if name in fields:
            note=fields.pop(name)
            if not isinstance(note,str) or len(note)>4000:raise ValueError('invalid action annotation')
    space=fields.pop('coordinate_space','pixels')
    if space not in ('pixels','absolute'):raise ValueError('explicit pixel coordinates required')
    short=kind.removeprefix('pyautogui.')
    method={'left_click':'click','right_click':'rightClick','middle_click':'middleClick',
            'rightclick':'rightClick','leftclick':'leftClick','middleclick':'middleClick',
            'doubleclick':'doubleClick','moveto':'moveTo','dragto':'dragTo',
            'double_click':'doubleClick','move':'moveTo','move_to':'moveTo','hover':'moveTo',
            'drag_to':'dragTo','press_key':'press','key':'press', 'type':'write','text':'write',
            'input_text':'write','typewrite':'write','finished':'done','infeasible':'fail',
            'wait':'wait'}.get(short.lower(),short)
    if short.isupper():
        method={'CLICK':'click','MOVE_TO':'moveTo','DRAG_TO':'dragTo','SCROLL':'scroll',
                'TYPING':'write','PRESS':'press','HOTKEY':'hotkey','WAIT':'wait','DONE':'done','FAIL':'fail'}.get(short,method)
    if method == 'fail':
        raise ValueError('Voluntary abandonment is forbidden. Continue using the GUI or revise the plan.')
    if method in ('done','wait','sleep'):
        for name in ('code','codes'):
            if name in fields and fields[name] in (None, '', []):
                fields.pop(name)
    if method in ('done','fail'):
        final_answer = fields.pop('answer', None)
        if isinstance(final_answer, dict):
            final_answer = json.dumps(final_answer, ensure_ascii=False)
        if final_answer is not None and (method != 'done' or not isinstance(final_answer,str)
                                        or len(final_answer)>2000):
            raise ValueError('done answer must be bounded text')
        if fields:raise ValueError('terminal action cannot contain executable fields')
        result['action']={'type':method}
        if final_answer is not None:result['action']['answer']=final_answer
        return result
    if method in ('wait','sleep'):
        seconds=_take(fields,('seconds','duration','value'))
        if fields:raise ValueError('unexpected wait fields')
        result['action']=({'type':'wait'} if seconds is None and method=='wait' else
                          {'type':'gui','code':_call('sleep',{'seconds':seconds})})
        return result
    mouse_methods=('click','rightClick','leftClick','middleClick','doubleClick','moveTo','dragTo')
    for field in ('code','codes'):
        if (method in mouse_methods and isinstance(fields.get(field),list)
                and len(fields[field])==2 and all(type(v) in (int,float) for v in fields[field])):
            xy=fields.pop(field)
            if 'coordinates' in fields and fields['coordinates']!=xy:raise ValueError('conflicting coordinates')
            fields['coordinates']=xy
    if method=='gui' and isinstance(fields.get('codes'),list) and len(fields['codes'])>=2:
        tokens=fields['codes']
        name=tokens[0].removeprefix('pyautogui.') if isinstance(tokens[0],str) else None
        if name in (*mouse_methods,'press','hotkey','write','scroll','sleep'):
            fields['code']=_call(name,args=tokens[1:]) if 'code' not in fields else fields['code']
            if fields['code']!=_call(name,args=tokens[1:]):raise ValueError('conflicting code/codes')
            fields.pop('codes')
    if method in ('press','hotkey') and isinstance(fields.get('code'),str) and '(' not in fields['code']:
        keys=fields.pop('code')
        if 'keys' in fields and fields['keys']!=keys:raise ValueError('conflicting key code')
        if ' ' in keys.strip() and keys!=' ':
            keys=keys.split();method='hotkey'
        fields['keys']=keys
    # A codes list under hotkey is a key chord, NOT a Python program.
    if method=='hotkey' and 'codes' in fields:
        keys=fields.pop('codes')
        if 'keys' in fields and fields['keys']!=keys:raise ValueError('conflicting hotkey keys')
        fields['keys']=keys
    elif 'codes' in fields:
        codes=fields.pop('codes')
        if not isinstance(codes,list) or len(codes)!=1 or not isinstance(codes[0],str):
            raise ValueError('exactly one GUI code string is required')
        if 'code' in fields and fields['code']!=codes[0]:raise ValueError('conflicting code/codes')
        fields['code']=codes[0]
    if method=='gui':
        if set(fields)!={'code'}:raise ValueError('GUI action requires only code')
        result['action']={'type':'gui','code':fields['code']};return result
    allowed=('click','rightClick','leftClick','middleClick','doubleClick','moveTo','dragTo',
             'press','hotkey','write','scroll')
    if method not in allowed:raise ValueError('unsupported action type: '+kind)
    if 'code' in fields:
        code=fields.pop('code')
        if fields or not isinstance(code,str):raise ValueError('ambiguous typed GUI code and arguments')
        if not kind.startswith('pyautogui.'):raise ValueError('typed code requires explicit pyautogui method')
        if not code.lstrip().startswith('pyautogui.'):
            tree=ast.parse(kind+'('+code+')',mode='eval')
            if not isinstance(tree.body,ast.Call):raise ValueError('literal call required')
            for arg in tree.body.args:ast.literal_eval(arg)
            for kw in tree.body.keywords:
                if kw.arg is None:raise ValueError('expanded arguments unavailable')
                ast.literal_eval(kw.value)
            code=ast.unparse(tree)
        if not code.strip().startswith(kind+'('):raise ValueError('typed method and code disagree')
        result['action']={'type':'gui','code':code};return result
    if method in ('press','hotkey'):
        keys=_take(fields,('keys','key','value','hotkey'))
        chord=isinstance(keys,str) and '+' in keys and keys!='+'
        if chord:keys=keys.split('+');method='hotkey'
        if method=='hotkey':
            if isinstance(keys,str):keys=[keys]
            if not isinstance(keys,list) or not keys:raise ValueError('hotkey requires explicit keys')
            if set(fields)-{'interval'}:raise ValueError('unexpected hotkey fields')
            code=_call('hotkey',fields,[normalize_key(k) for k in keys])
        else:
            keys=[normalize_key(k) for k in keys] if isinstance(keys,list) else normalize_key(keys)
            code=_call('press',dict(fields,keys=keys))
    elif method=='write':
        text=_take(fields,('message','text','content','value'))
        code=_call('write',dict(fields,message=text))
    else:
        xy=_take(fields,('coordinate','coordinates','position'))
        if xy is not None:
            if not isinstance(xy,(list,tuple)) or len(xy)!=2:raise ValueError('coordinate must be a pixel pair')
            for k,v in zip(('x','y'),xy):
                if k in fields and fields[k]!=v:raise ValueError('conflicting coordinates')
                fields[k]=v
        for k in ('x','y'):
            if isinstance(fields.get(k),float) and fields[k].is_integer():fields[k]=int(fields[k])
        if method=='click':
            clicks=_take(fields,('clicks','num_clicks'))
            if clicks is not None:fields['clicks']=clicks
        if method=='scroll':
            clicks=_take(fields,('clicks','amount'))
            direction=fields.pop('direction',None)
            if direction is not None:
                if direction not in ('up','down') or type(clicks) is not int or clicks<0:
                    raise ValueError('scroll direction requires a nonnegative explicit wheel amount')
                clicks=clicks if direction=='up' else -clicks
            fields['clicks']=clicks
        code=_call(method,fields)
    result['action']={'type':'gui','code':code}
    return result
