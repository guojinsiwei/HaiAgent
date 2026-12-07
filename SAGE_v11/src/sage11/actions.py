"""Independent typed GUI action validation and safe legacy reply extraction."""
from dataclasses import dataclass
import ast
import json
from io import BytesIO
import math
import re

from PIL import Image
from .core import unique_object


@dataclass(frozen=True)
class Action:
    kind: str
    args: dict


FIELDS = {"click": {"x", "y"}, "double_click": {"x", "y"}, "right_click": {"x", "y"},
          "triple_click": {"x", "y"}, "middle_click": {"x", "y"},
          "move": {"x", "y"}, "drag": {"x", "y", "to_x", "to_y"}, "scroll": {"dx", "dy"},
          "type": {"text"}, "press": {"key"}, "hotkey": {"keys"}, "wait": {"seconds"},
          "done": {"answer"}, "blocked": {"reason"}}
MODIFIABLE = {'click','double_click','triple_click','right_click','middle_click','move','drag','scroll','press','type'}
_BARE_GUI_CALLS = {"click", "doubleClick", "rightClick", "tripleClick", "hotkey",
                   "press", "write", "scroll", "moveTo"}


# Public OpenCUA/PyAutoGUI wire conventions. SAGE's typed objects are internal.
SOLVER_PROTOCOL = '''Return one python code block with the next GUI action, then observe.
original_task is authoritative. The contract and plan are fallible summaries.
Preserve the named application and object; never replace an application panel with an OS icon.
Use checkpoints and failed_routes to continue unfinished work without repeating failed routes.
Always include executable action syntax. A narrative description alone is incomplete.
Use literal screenshot-pixel coordinates and literal text. Examples:
pyautogui.click(x=100, y=100)
pyautogui.doubleClick(x=100, y=100)
pyautogui.tripleClick(x=100, y=100)
pyautogui.rightClick(x=100, y=100)
pyautogui.hotkey('ctrl', 'a')
pyautogui.press('enter')
pyautogui.write('text', interval=0.01)
pyautogui.moveTo(100,100); pyautogui.dragTo(200,200,duration=0.5)
pyautogui.scroll(-3)  # wheel notches, negative scrolls down
pyautogui.hscroll(3)  # positive scrolls right
computer.wait()
computer.terminate(status="success", answer="requested answer")
Use computer.terminate(status="failure", answer="obstacle") when blocked.
Completion requires visible evidence and independent verification. Never execute arbitrary Python.'''


def keys(value):
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not value or any(not isinstance(k, str) or not k.strip() for k in value):
        raise ValueError("keys require a nonempty string or list")
    names = {"control":"ctrl", "return":"enter", "escape":"esc", "pageup":"pgup", "pagedown":"pgdn",
             "command":"command", "super":"win", "windows":"win", "minus":"-", "plus":"+",
             "period":".", "comma":",", "slash":"/", "backslash":"\\", "equal":"="}
    result = [names.get(part.strip().lower(),part.strip().lower()) for item in value
              for part in ([item] if item == "+" else item.split("+"))]
    if not 1 <= len(result) <= 6 or any(not k for k in result):
        raise ValueError("invalid key combination")
    return result


def normalize(value):
    if not isinstance(value, dict) or set(value) - {"kind", "args", "modifiers", "meta", "with_ctrl"} or not {"kind","args"} <= value.keys():
        raise ValueError("action requires kind and args")
    kind, args = value["kind"], value["args"]
    if not isinstance(kind,str):
        raise ValueError("action kind must be text")
    if kind == "wait" and type(args) in (int,float):
        args = {"seconds":args}
    if kind == "hotkey" and isinstance(args,(list,str)):
        args = {"keys":args}
    if not isinstance(args,dict):
        raise ValueError("action args must be an object")
    args = dict(args)
    if kind == "drag":
        for alias,target in (("x1","x"),("y1","y"),("x2","to_x"),("y2","to_y")):
            if alias in args:
                if target in args and args[target] != args[alias]:
                    raise ValueError("conflicting drag coordinates")
                args[target] = args.pop(alias)
    if kind == "hotkey" and "keys" in args:
        args["keys"] = keys(args["keys"])
    if kind == "press" and "key" in args:
        sequence = keys(args["key"])
        if len(sequence) != 1:
            raise ValueError("use hotkey for a key combination")
        args["key"] = sequence[0]
    for key in ("x","y","to_x","to_y"):
        if key in args and isinstance(args[key],str) and re.fullmatch(r"[+-]?\d+",args[key]):
            args[key] = int(args[key])
    modifiers = keys(value["modifiers"]) if value.get("modifiers") else []
    if "with_ctrl" in value:
        if type(value["with_ctrl"]) is not bool:
            raise ValueError("with_ctrl requires a boolean")
        if value["with_ctrl"]:
            modifiers.append("ctrl")
    meta = value.get("meta",{})
    if not isinstance(meta,dict) or set(meta) - {"ctrl","shift","alt","win","command"} or any(type(v) is not bool for v in meta.values()):
        raise ValueError("unsupported action metadata")
    modifiers += [k for k,v in meta.items() if v]
    if modifiers:
        if kind not in MODIFIABLE:
            raise ValueError("unsupported modified action")
        if "modifiers" in args:
            raise ValueError("duplicate modifier specification")
        args["modifiers"] = list(dict.fromkeys(modifiers))
    if "modifiers" in args:
        args["modifiers"] = keys(args["modifiers"])
        if any(k not in {"ctrl","shift","alt","win","command"} for k in args["modifiers"]):
            raise ValueError("invalid modifier key")
    return {"kind":kind,"args":args}


def validate(value, png):
    value = normalize(value)
    kind, args = value["kind"], value["args"]
    if not isinstance(kind, str) or kind not in FIELDS or not isinstance(args, dict):
        raise ValueError("unsupported action")
    fields = FIELDS[kind] | ({"x", "y"} if kind == "scroll" and {"x", "y"} & args.keys() else set())
    if "modifiers" in args and kind in MODIFIABLE:
        fields = fields | {"modifiers"}
    if args.keys() != fields:
        raise ValueError("unexpected action arguments")
    with Image.open(BytesIO(png)) as im:
        width, height = im.size
    for key, val in args.items():
        if key in {"x", "to_x", "y", "to_y"}:
            if type(val) is not int or not 0 <= val < (width if key.endswith("x") else height):
                raise ValueError("coordinate outside screenshot")
        elif key in {"dx", "dy"}:
            if type(val) is not int:
                raise ValueError("scroll must use integer pixels")
        elif key == "seconds":
            if type(val) not in (int, float) or not math.isfinite(val) or not 0 <= val <= 30:
                raise ValueError("invalid wait")
        elif key in {"keys","modifiers"}:
            if not isinstance(val, list) or not 1 <= len(val) <= 6 or any(not isinstance(k, str) or not k for k in val):
                raise ValueError("invalid hotkey")
        elif not isinstance(val, str) or key in {"key", "reason"} and not val.strip():
            raise ValueError("invalid text argument")
    return Action(kind, dict(args))


def action_json(text):
    decoder = json.JSONDecoder(object_pairs_hook=unique_object)
    # Decode complete objects and advance past them, including nested text/args.
    found = []
    cursor = 0
    while True:
        start = text.find("{",cursor)
        if start < 0:
            return found
        try:
            value,length = decoder.raw_decode(text[start:])
        except json.JSONDecodeError:
            if text.lstrip().startswith("{"):
                raise ValueError("invalid action JSON")
            cursor = start+1
            continue
        cursor = start+length
        if not isinstance(value,dict) or not ({"kind","action_type"} & value.keys()):
            raise ValueError("JSON object has no supported action type")
        found.append(value)


def _single_json_action(text, png):
    """Decode one explicit GUI action and validate it against the current screenshot."""
    value = json.loads(text, object_pairs_hook=unique_object)
    if not isinstance(value, dict) or set(value) != {"kind", "args"} or not isinstance(value["args"], dict):
        raise ValueError("expected one GUI action with kind and args")
    kind, args = value["kind"], value["args"]
    if kind == "click" and set(args) in ({"point"}, {"point", "bbox"}):
        point = args["point"]
        if not isinstance(point, list) or len(point) != 2 or any(type(n) is not int for n in point):
            raise ValueError("point requires two integer screenshot coordinates")
        x, y = point
        if "bbox" in args:
            box = args["bbox"]
            if not isinstance(box, list) or len(box) != 4 or any(type(n) is not int for n in box):
                raise ValueError("invalid bounding box")
            with Image.open(BytesIO(png)) as image:
                width, height = image.size
            left, top, right, bottom = box
            if not (0 <= left <= x <= right < width and 0 <= top <= y <= bottom < height):
                raise ValueError("point and bounding box disagree")
        value = {"kind": "click", "args": {"x": x, "y": y}}
    elif kind == "hotkey" and isinstance(args.get("keys"), list) and "click" in args["keys"]:
        chord = args["keys"]
        if (set(args) != {"keys", "x", "y"} or not 2 <= len(chord) <= 6 or chord[-1] != "click"
                or any(k not in ("ctrl", "shift", "alt", "win", "command") for k in chord[:-1])
                or len(set(chord[:-1])) != len(chord) - 1):
            raise ValueError("expected modifier keys followed by one click")
        value = {"kind": "click", "args": {"x": args["x"], "y": args["y"], "modifiers": chord[:-1]}}
    return validate(value, png)


def single_action_retry(text, png):
    """Decode one literal proposal on the existing frame without choosing among alternatives."""
    text = text.strip()
    if text.startswith("{") or "```" not in text:
        return _single_json_action(text, png)

    parts = text.split("```")
    if len(parts) != 3 or parts[2].strip():
        raise ValueError("expected one final Python block")
    preface, fenced, _ = parts
    # A prose preface may describe the screen. A second literal instruction
    # outside the fence makes the intended action ambiguous.
    if re.search(r"[{}=]|\b(?:pyautogui|computer|time)\s*\.|\b\w+\s*\(|"
                 r"(?m:^\s*(?:import|from|def|class|raise|exec)\s+)", preface):
        raise ValueError("code outside the action block")
    tag, newline, body = fenced.partition("\n")
    if newline and tag.strip().lower() == "json" and not preface.strip():
        return _single_json_action(body, png)
    if not newline or tag.strip().lower() not in {"", "python", "py"}:
        raise ValueError("expected a Python action block")
    try:
        statements = ast.parse(body.strip()).body
    except SyntaxError as exc:
        raise ValueError("invalid action syntax") from exc
    if not statements or not isinstance(statements[-1], ast.Expr) or not isinstance(statements[-1].value, ast.Call):
        raise ValueError("expected one literal GUI call")
    for statement in statements[:-1]:
        if not isinstance(statement, ast.Import) or any(
                n.name not in {"time", "pyautogui"} or n.asname for n in statement.names):
            raise ValueError("unexpected statement before the GUI call")
    call = statements[-1].value
    if isinstance(call.func, ast.Name) and call.func.id in _BARE_GUI_CALLS:
        call.func = ast.Attribute(value=ast.Name(id="pyautogui"), attr=call.func.id)
    if (not isinstance(call.func, ast.Attribute) or not isinstance(call.func.value, ast.Name)
            or call.func.value.id not in {"pyautogui", "computer", "time"}):
        raise ValueError("expected a GUI call")
    try:
        return parse(ast.unparse(call), png, extended=True)
    except (TypeError, OverflowError) as exc:
        raise ValueError("invalid GUI arguments") from exc


def parse_sequence(text, png, *, extended=False):
    blocks = re.findall(r"```[^\n]*\n(.*?)```", text, re.S)
    if "```" in text and len(blocks) * 2 != text.count("```"):
        raise ValueError("unclosed action block")
    if len(blocks)>1:
        # Some upstream replies encode one action twice: Python plus JSON point annotation.
        # Preserve the executable sequence only when both representations agree exactly.
        if len(blocks)==2 and sum(block.lstrip().startswith('{') for block in blocks)==1:
            json_block=next(block for block in blocks if block.lstrip().startswith('{'))
            code_block=next(block for block in blocks if not block.lstrip().startswith('{'))
            code=parse_sequence(code_block,png,extended=extended)
            annotation=parse_sequence(json_block,png,extended=extended)
            controls=[a for a in code if a.kind!='wait']
            if controls and controls==annotation:
                return code
        # OpenCUA traces sometimes append an explicit `code` wait suffix after the
        # executable Python block. Preserve both bounded atoms, not alternative plans.
        fence_tags=re.findall(r'(?m)^\s*```([A-Za-z_]\w*)[ \t]*\n',text)
        if len(blocks)==2 and fence_tags and fence_tags[-1].strip()=='code':
            leading=parse_sequence(blocks[0],png,extended=extended)
            trailing=parse_sequence(blocks[1],png,extended=extended)
            if leading and all(a.kind not in {'done','blocked'} for a in leading) and trailing and all(a.kind=='wait' for a in trailing):
                return leading+trailing
        raise ValueError('ambiguous multiple action blocks; return one current action sequence')
    if not blocks:
        if "{" in text:
            blocks = [text]
        else:
            try:
                ast.parse(text)
                blocks = [text]
            except SyntaxError:
                blocks = ["\n".join(line[match.start():] for line in text.splitlines()
                                    if (match := re.search(r"(?:pyautogui\.|computer\.|time\.sleep\(|^\s*import )", line)))]
    proposals = []
    def append(value):
        value=normalize(value)
        if not extended and value["kind"] == "middle_click":
            raise ValueError("unsupported action")
        args=value['args']
        seconds=args.get('seconds')
        if (value['kind']=='wait' and set(args)=={'seconds'} and type(seconds) in (int,float)
            and math.isfinite(seconds) and 30<seconds<=300):
            while seconds>0:
                duration=min(30,seconds)
                proposals.append(validate({'kind':'wait','args':{'seconds':duration}},png))
                seconds-=duration
        else:
            proposals.append(validate(value,png))
    for block in blocks:
        values = action_json(block) if "{" in block and not re.search(r"(?m)^\s*(?:pyautogui|computer|time)\s*\.",block) else []
        if values:
            for value in values:
                if set(value) in ({'action_type','parameters'},{'action_type','args'}) and value['action_type']!='scroll':
                    kind=value['action_type']
                    arguments=value.get('parameters',value.get('args'))
                    if kind in {'click','double_click','triple_click','right_click','move'} and isinstance(arguments,dict) and 'point' in arguments:
                        if set(arguments)-{'point','bbox'} or not isinstance(arguments['point'],list) or len(arguments['point'])!=2:
                            raise ValueError('invalid point annotation')
                        arguments=dict(zip(('x','y'),arguments['point']))
                    value={'kind':kind,'args':arguments}
                if set(value) == {"action_type", "parameters"} and value["action_type"] == "scroll":
                    p = value["parameters"]
                    if not isinstance(p, dict) or set(p) - {"direction", "point", "magnitude_pixels", "bbox"}:
                        raise ValueError("invalid scroll parameters")
                    magnitude = p.get("magnitude_pixels")
                    if isinstance(magnitude, str) and magnitude.isdecimal():
                        magnitude = int(magnitude)
                    if type(magnitude) is not int or magnitude < 0:
                        raise ValueError("invalid scroll distance")
                    offsets = {"down": (0, magnitude), "up": (0, -magnitude),
                               "right": (magnitude, 0), "left": (-magnitude, 0)}
                    point = p.get("point")
                    if p.get("direction") not in offsets or not isinstance(point, list) or len(point) != 2:
                        raise ValueError("invalid scroll target")
                    dx, dy = offsets[p["direction"]]
                    value = {"kind": "scroll", "args": dict(x=point[0], y=point[1], dx=dx, dy=dy)}
                append(value)
            continue
        try:
            nodes = ast.parse(block).body
        except SyntaxError as exc:
            raise ValueError("invalid action syntax") from exc
        held = []
        for node in nodes:
            if isinstance(node, ast.Import) and all(n.name in {"pyautogui", "time"} and n.asname is None for n in node.names):
                continue
            call = node.value if isinstance(node, ast.Expr) else None
            if isinstance(call,ast.Call) and isinstance(call.func,ast.Name) and call.func.id in _BARE_GUI_CALLS:
                call.func = ast.Attribute(value=ast.Name(id='pyautogui',ctx=ast.Load()),attr=call.func.id,ctx=ast.Load())
            if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute)
                    or not isinstance(call.func.value, ast.Name) or call.func.value.id not in {"pyautogui", "computer", "time"}):
                raise ValueError("expected literal GUI action")
            try:
                args = [ast.literal_eval(v) for v in call.args]
                kw = {v.arg: ast.literal_eval(v.value) for v in call.keywords}
            except (ValueError, TypeError) as exc:
                raise ValueError("arguments must be literals") from exc
            if None in kw or len(kw) != len(call.keywords):
                raise ValueError("duplicate or expanded keyword")
            name = call.func.attr
            namespace = call.func.value.id
            name = {'right_click':'rightClick','rightclick':'rightClick','double_click':'doubleClick',
                    'doubleclick':'doubleClick','triple_click':'tripleClick','tripleclick':'tripleClick'}.get(name,name)
            if name in {'click','doubleClick','rightClick','tripleClick'} and 'keys' in kw:
                if '_keys' in kw or 'modifiers' in kw:
                    raise ValueError('duplicate modifier specification')
                kw['modifiers'] = kw.pop('keys')
            if '_keys' in kw:
                if 'modifiers' in kw:
                    raise ValueError('duplicate modifier specification')
                kw['modifiers'] = kw.pop('_keys')
            if namespace == 'pyautogui' and name == 'wait':
                name='sleep'
                if not args and not kw:args=[1]
            if namespace=='pyautogui':
                positional={
                    'click':['x','y','clicks','interval','button','duration'],
                    'doubleClick':['x','y','interval','button','duration'],
                    'tripleClick':['x','y','interval','button','duration'],
                    'rightClick':['x','y','duration'],
                    'write':['text','interval'],'typewrite':['text','interval'],
                    'moveTo':['x','y','duration'],'dragTo':['x','y','duration','button'],
                    'press':['key','presses','interval'],
                }.get(name)
                if positional is not None:
                    if len(args)>len(positional) or set(positional[:len(args)]) & kw.keys():
                        raise ValueError('invalid positional arguments')
                    kw=dict(zip(positional,args)) | kw
                    args=[]
            if namespace == "time" or name == "sleep" and namespace == "pyautogui":
                if name != "sleep" or not (len(args)==1 and not kw or not args and set(kw)=={"seconds"}):
                    raise ValueError("unsupported time call")
                seconds = args[0] if args else kw["seconds"]
                append({"kind":"wait", "args":{"seconds":seconds}})
                continue
            if namespace == "computer":
                if name == "wait" and not args and not kw:
                    value = {"kind":"wait", "args":{"seconds":1}}
                elif extended and name == "wait" and not args and set(kw) == {"seconds"}:
                    # A single wait counts as one action, under the native duration limit.
                    value = {"kind": "wait", "args": {"seconds": kw["seconds"]}}
                    proposals.append(validate(value, png))
                    continue
                elif name == "terminate" and not args and set(kw) <= {"status", "answer"}:
                    if kw.get("status") == "success":
                        value = {"kind":"done", "args":{"answer":kw.get("answer", "")}}
                    elif kw.get("status") in {"failure", "fail"}:
                        value = {"kind":"blocked", "args":{"reason":kw.get("answer") or "Solver reported blocked"}}
                    else:
                        raise ValueError("invalid terminal status")
                else:
                    raise ValueError("unsupported computer call")
                append(value)
                continue
            if name in {"keyDown","keyUp"}:
                if len(args)!=1 or kw:
                    raise ValueError("modifier call requires one key")
                key = keys(args[0])
                if len(key)!=1 or key[0] not in {"ctrl","shift","alt","win","command"}:
                    raise ValueError("unsupported held key")
                if name=="keyDown":
                    if key[0] in held:
                        raise ValueError("duplicate keyDown")
                    held.append(key[0])
                elif key[0] not in held:
                    raise ValueError("keyUp without matching keyDown")
                else:
                    held.remove(key[0])
                continue
            schema = {"click": ("click", ["x", "y"]), "doubleClick": ("double_click", ["x", "y"]),
                      "tripleClick": ("triple_click", ["x", "y"]),
                      "rightClick": ("right_click", ["x", "y"]), "moveTo": ("move", ["x", "y"]),
                      "write": ("type", ["text"]), "typewrite": ("type", ["text"]), "press": ("press", ["key"])}
            explicit_modifiers=[]
            for modifier in ('ctrl','shift','alt','win','command'):
                if modifier in kw:
                    enabled=kw.pop(modifier)
                    if type(enabled) is not bool:
                        raise ValueError('modifier flag must be boolean')
                    if enabled:explicit_modifiers.append(modifier)
            if explicit_modifiers:
                kw['modifiers']=list(dict.fromkeys(keys(kw['modifiers'])+explicit_modifiers)) if 'modifiers' in kw else explicit_modifiers
            presses=kw.pop('presses',1) if name=='press' else 1
            if type(presses) is not int or not 1<=presses<=100:
                raise ValueError('press count must be an integer in 1..100')
            if name=='dragTo' and 'button' in kw:
                if kw.pop('button')!='left':
                    raise ValueError('only left-button drag supported')
            if name in {'doubleClick','tripleClick'} and kw.pop('button','left')!='left':
                raise ValueError('only left-button multiple click supported')
            for timing in ("duration", "interval"):
                if timing in kw:
                    v = kw.pop(timing)
                    if type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 10:
                        raise ValueError("invalid timing")
            alias = "message" if name in {"write","typewrite"} else "keys" if name=="press" else None
            target = "text" if name in {"write","typewrite"} else "key"
            if alias and alias in kw:
                if target in kw:
                    raise ValueError("duplicate text/key argument")
                kw[target] = kw.pop(alias)
            if name == "click":
                clicks, button = kw.pop("clicks", 1), kw.pop("button", "left")
                variants = {(1,"left"): "click", (2,"left"): "doubleClick", (3,"left"): "tripleClick", (1,"right"): "rightClick"}
                if extended:
                    variants[(1, "middle")] = "middleClick"
                    schema["middleClick"] = ("middle_click", ["x", "y"])
                if type(clicks) is not int or not isinstance(button,str) or (clicks,button) not in variants:
                    raise ValueError("unsupported click count or button")
                name = variants[clicks,button]
            if name == "hotkey" and not kw:
                value = {"kind": "hotkey", "args": {"keys": args}}
            elif name in {"scroll","hscroll","vscroll"}:
                names = ["clicks","x","y"]
                if len(args)>3 or set(names[:len(args)]) & kw.keys() or set(kw)-set(names):
                    raise ValueError("invalid wheel arguments")
                wheel = dict(zip(names,args)) | kw
                count = wheel.pop("clicks",None)
                if type(count) is not int:
                    raise ValueError("wheel clicks must be integer detents")
                value = {"kind":"scroll", "args":dict(wheel,dx=120*count if name=="hscroll" else 0,
                                                      dy=0 if name=="hscroll" else -120*count)}
            elif name == "dragTo" and proposals and proposals[-1].kind == "move":
                if len(args) > 2 or set(kw) - {"x", "y"} or set(["x", "y"][:len(args)]) & kw.keys():
                    raise ValueError("invalid drag")
                point = dict(zip(["x", "y"], args)) | kw
                start = proposals.pop().args
                value = {"kind": "drag", "args": {**start, "to_x": point.get("x"), "to_y": point.get("y")}}
            elif name in schema:
                kind, names = schema[name]
                if len(args) > len(names) or set(names[:len(args)]) & kw.keys():
                    raise ValueError("invalid positional arguments")
                value = {"kind": kind, "args": dict(zip(names, args)) | kw}
            else:
                raise ValueError("unsupported GUI function")
            if held:
                value["args"]["modifiers"] = list(dict.fromkeys(held+value['args'].get('modifiers',[])))
            sequence_keys=value['args'].get('text') if value['kind']=='type' else value['args'].get('key') if value['kind']=='press' else None
            if isinstance(sequence_keys,list):
                if not 1<=len(sequence_keys)<=100:
                    raise ValueError('key sequence must have 1..100 entries')
                for _ in range(presses):
                    for key in sequence_keys:
                        arguments={'key':key}
                        if 'modifiers' in value['args']:arguments['modifiers']=value['args']['modifiers']
                        append({'kind':'press','args':arguments})
                continue
            for _ in range(presses):
                append(value)
        if held:
            raise ValueError("held modifier is missing keyUp")
    if not proposals or len(proposals) > 1 and any(a.kind in {"done", "blocked"} for a in proposals):
        raise ValueError("missing action or mixed terminal")
    return proposals


def parse(text, png, *, extended=False):
    proposals = parse_sequence(text, png, extended=extended)
    if len(proposals) != 1:
        raise ValueError('multiple actions require the sequence execution interface; nothing executed')
    return proposals[0]
