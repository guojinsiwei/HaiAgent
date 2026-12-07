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
          "triple_click": {"x", "y"},
          "move": {"x", "y"}, "drag_to": {"x", "y"}, "drag": {"x", "y", "to_x", "to_y"}, "scroll": {"dx", "dy"},
          "type": {"text"}, "press": {"key"}, "hotkey": {"keys"}, "wait": {"seconds"},
          "done": {"answer"}, "blocked": {"reason"}}
MODIFIABLE = {'click','double_click','triple_click','right_click','move','drag','drag_to','scroll','press','type'}


# Public OpenCUA/PyAutoGUI wire conventions. SAGE's typed objects are internal.
SOLVER_RULES = '''original_task is authoritative. The contract and plan are fallible summaries.
Preserve the named application and object; never replace an application panel with an OS icon.
Use checkpoints and failed_routes to continue unfinished work without repeating failed routes.
Use remaining_budget to prioritize unfinished edits, saving and verification. A low budget is never evidence of completion.
Always include executable action syntax. A narrative description alone is incomplete.
Use literal screenshot-pixel coordinates and literal text. Never execute arbitrary Python.
Completion requires visible evidence and independent Critic verification.
'''

SOLVER_PROTOCOL = SOLVER_RULES + '''Return one python code block with the next GUI action, then observe.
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
Both terminal actions remain available in every candidate workflow. Never substitute wait for a completion or infeasibility claim.
Do not output drafts, corrections or alternative blocks. Never assign to pyautogui functions.
Emit termination alone after observing the final GUI action. Wheel calls take one integer detent count;
use small scrolls and observe. Never mix pixel deltas with PyAutoGUI wheel detents.
Completion requires visible evidence and independent verification. Never execute arbitrary Python.'''

JSON_SOLVER_PROTOCOL = SOLVER_RULES + '''The last action proposal failed validation.
Return exactly one JSON object {"kind":...,"args":{...}}, without fences, prose or alternatives.
Kinds and exact args: click/double_click/triple_click/right_click/move {x,y};
drag {x,y,to_x,to_y}; drag_to {x,y} from the current cursor; scroll {dx,dy} in pixels;
type {text}; press {key}; hotkey {keys:[...]}; wait {seconds}; done {answer}; blocked {reason}.
Mouse controls, typing, pressing and scrolling may add modifiers:[ctrl/shift/alt/win/command] to args.
Use done to request independent completion review and blocked for a concrete obstacle.
Wait is only for transient GUI activity. Never use wait as completion.
'''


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


def collapse_mouse_drags(nodes):
    """Lower a complete, adjacent left-button gesture; never leave a button held."""
    def named(node, name):
        call = node.value if isinstance(node, ast.Expr) else None
        return (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                and isinstance(call.func.value, ast.Name)
                and call.func.value.id == 'pyautogui' and call.func.attr == name)

    def left_button(node):
        call = node.value
        return (not call.args and (not call.keywords or
                len(call.keywords) == 1 and call.keywords[0].arg == 'button'
                and isinstance(call.keywords[0].value, ast.Constant)
                and call.keywords[0].value.value == 'left'))

    result, i = [], 0
    while i < len(nodes):
        group = nodes[i:i+4]
        if (len(group) == 4 and all(named(n, name) for n, name in
                zip(group, ('moveTo', 'mouseDown', 'moveTo', 'mouseUp')))
                and left_button(group[1]) and left_button(group[3])):
            # Coordinates/timing still pass the ordinary literal parser below.
            group[2].value.func.attr = 'dragTo'
            result.extend((group[0], group[2]))
            i += 4
        else:
            result.append(nodes[i])
            i += 1
    return result


def parse_sequence(text, png):
    return _parse_sequence(text, png, fenced=False)


def json_actions(text):
    """Consume a whole JSON action body, including consecutive literal actions."""
    decoder = json.JSONDecoder(object_pairs_hook=unique_object)
    remaining = text.strip()
    values = []
    while remaining:
        value, end = decoder.raw_decode(remaining)
        if not isinstance(value, dict):
            raise ValueError("expected a JSON action object")
        values.append(value)
        remaining = remaining[end:].lstrip()
    return values


def _parse_sequence(text, png, *, fenced):
    blocks = re.findall(r"```[^\n]*\n(.*?)```", text, re.S)
    if text.count("```") == 1:
        # A missing closing fence is recoverable only with a complete valid body.
        prefix, body = text.split("```", 1)
        if re.search(r"(?:pyautogui\.|computer\.|time\.sleep\(|[{}])", prefix):
            raise ValueError("conflicting action before unclosed action fence")
        body = body.strip()
        header, separator, rest = body.partition("\n")
        if header.strip() in {'python', 'code', 'json'}:
            body = rest if separator else ''
        try:
            ast.parse(body)
        except SyntaxError as exc:
            raise ValueError('incomplete action body in unclosed fence') from exc
        return _parse_sequence(body, png, fenced=True)
    if "```" in text and len(blocks) * 2 != text.count("```"):
        raise ValueError("unclosed action block")
    if len(blocks)>1:
        # Duplicate representations are harmless only if every validated action agrees.
        sequences = [_parse_sequence(block, png, fenced=True) for block in blocks]
        if all(sequence == sequences[0] for sequence in sequences[1:]):
            return sequences[0]
        # Some upstream replies encode one action twice: Python plus JSON point annotation.
        # Preserve the executable sequence only when both representations agree exactly.
        if len(blocks)==2 and sum(block.lstrip().startswith('{') for block in blocks)==1:
            json_index = next(i for i, block in enumerate(blocks) if block.lstrip().startswith('{'))
            annotation, code = sequences[json_index], sequences[1 - json_index]
            controls=[a for a in code if a.kind!='wait']
            if controls and controls==annotation:
                return code
        # OpenCUA traces sometimes append an explicit `code` wait suffix after the
        # executable Python block. Preserve both bounded atoms, not alternative plans.
        fence_tags=re.findall(r'(?m)^\s*```([A-Za-z_]\w*)[ \t]*\n',text)
        if len(blocks)==2 and fence_tags and fence_tags[-1].strip()=='code':
            leading, trailing = sequences
            if leading and all(a.kind not in {'done','blocked'} for a in leading) and trailing and all(a.kind=='wait' for a in trailing):
                return leading+trailing
        raise ValueError('ambiguous multiple action blocks; return one current action sequence')
    fenced = fenced or bool(blocks)
    if not blocks:
        if "{" in text:
            blocks = [text]
        else:
            try:
                ast.parse(text)
                blocks = [text]
            except SyntaxError:
                if fenced:
                    raise ValueError("invalid syntax in action block") from None
                blocks = ["\n".join(line[match.start():] for line in text.splitlines()
                                    if (match := re.search(r"(?:pyautogui\.|computer\.|time\.sleep\(|^\s*import )", line)))]
    proposals = []
    def append(value):
        value=normalize(value)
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
        # A fenced action body must be consumed in full. A valid JSON prefix
        # followed by a different command is not a faithful representation.
        if block.lstrip().startswith("{"):
            values = json_actions(block)
        elif not fenced and "{" in block and not re.search(r"(?m)^\s*(?:pyautogui|computer|time)\s*\.",block):
            values = action_json(block)
        else:
            values = []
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
            nodes = collapse_mouse_drags(ast.parse(block).body)
        except SyntaxError as exc:
            raise ValueError("invalid action syntax") from exc
        held = []
        for node in nodes:
            if isinstance(node, ast.Import) and all(n.name in {"pyautogui", "time"} and n.asname is None for n in node.names):
                continue
            call = node.value if isinstance(node, ast.Expr) else None
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "action":
                if len(call.args) != 1 or call.keywords:
                    raise ValueError("action wrapper requires one literal PyAutoGUI call")
                inner = call.args[0]
                if (not isinstance(inner, ast.Call) or not isinstance(inner.func, ast.Attribute)
                        or not isinstance(inner.func.value, ast.Name) or inner.func.value.id != "pyautogui"):
                    raise ValueError("action wrapper requires one literal PyAutoGUI call")
                call = inner
            if isinstance(call,ast.Call) and isinstance(call.func,ast.Name) and call.func.id in {
                    'click','doubleClick','rightClick','tripleClick','hotkey','press','write','scroll','moveTo'}:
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
                if name == 'type':
                    name = 'write'  # Representation alias; literal text is preserved.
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
                if name == "wait" and not args and set(kw) <= {"seconds"}:
                    value = {"kind":"wait", "args":{"seconds":kw.get("seconds",1)}}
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
            elif name == "dragTo":
                # Native dragTo starts at the actual cursor. Do not invent a start point.
                value = {"kind": "drag_to", "args": kw}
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


def parse(text, png):
    proposals = parse_sequence(text,png)
    if len(proposals) != 1:
        raise ValueError('multiple actions require the sequence execution interface; nothing executed')
    return proposals[0]
