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
        elif node.func.attr == 'typewrite':
            node.func.attr = 'write'
            changed = True
    return ast.unparse(ast.fix_missing_locations(tree)) if changed else code


def normalize_typed_action(answer):
    result = copy.deepcopy(answer)
    action = result.get('action')
    if not isinstance(action, dict):
        raise ValueError('action must be an object')
    if 'codes' in action:
        codes = action.pop('codes')
        if not isinstance(codes, list) or len(codes) != 1 or not isinstance(codes[0], str):
            raise ValueError('exactly one GUI code string is required')
        if 'code' in action and action['code'] != codes[0]:
            raise ValueError('conflicting code/codes')
        action['code'] = codes[0]
    kind = action.get('type')
    if isinstance(kind, str) and kind.startswith('pyautogui.'):
        method = kind.split('.', 1)[1]
        if method not in ('click','rightClick','leftClick','middleClick','doubleClick','moveTo','dragTo',
                          'hotkey','press','write','typewrite','scroll','sleep'):
            raise ValueError('unsupported typed GUI operation')
        fields = {k: v for k, v in action.items() if k not in ('type','code')}
        if 'code' in action:
            if fields:
                raise ValueError('ambiguous typed GUI code and arguments')
            code = action['code']
            if not isinstance(code, str):
                raise ValueError('GUI code must be text')
            # Some providers emit only the literal argument tuple alongside type.
            if not code.lstrip().startswith('pyautogui.'):
                candidate = ast.parse(kind + '(' + code + ')', mode='eval')
                for arg in candidate.body.args:
                    ast.literal_eval(arg)
                for kw in candidate.body.keywords:
                    if kw.arg is None:raise ValueError('expanded arguments unavailable')
                    ast.literal_eval(kw.value)
                code = ast.unparse(candidate)
            if not code.strip().startswith(kind + '('):
                raise ValueError('typed GUI method and code disagree')
        else:
            code = kind + '(' + ', '.join(k + '=' + repr(v) for k, v in fields.items()) + ')'
        action = {'type': 'gui', 'code': code}
    elif kind == 'gui' and set(action) - {'type','code'}:
        raise ValueError('unexpected GUI fields')
    elif kind in ('wait','done','fail') and set(action) - {'type'}:
        raise ValueError('terminal/wait action cannot contain executable fields')
    result['action'] = action
    return result
