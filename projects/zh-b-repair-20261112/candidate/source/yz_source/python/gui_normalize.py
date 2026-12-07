"""Statically lower finite GUI programs to literal keyboard/mouse calls.

No model code is evaluated. Files, network, dynamic attributes and while loops
are unavailable. Harmless local syntax is erased before coordinate projection.
"""
import ast
import math
import operator
import re
import json

ALLOWED = {'click', 'doubleClick', 'tripleClick', 'rightClick', 'middleClick',
           'moveTo', 'moveRel', 'dragTo', 'dragRel', 'mouseDown', 'mouseUp',
           'scroll', 'hscroll', 'vscroll', 'write', 'typewrite', 'press',
           'hotkey', 'keyDown', 'keyUp', 'sleep'}
LIMIT = 10000


class Compiler:
    def __init__(self):
        self.modules = {n: n for n in ('pyautogui', 'pyperclip', 'time', 'computer')}
        self.functions = {}
        self.output = []
        self.depth = 0
        self.visited = 0

    def bounded(self, value):
        if value is None or isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            if math.isfinite(value) and abs(value) <= 100000:
                return value
        elif isinstance(value, str) and len(value) <= 20000:
            return value
        elif isinstance(value, (list, tuple)) and len(value) <= LIMIT:
            for child in value:
                self.bounded(child)
            return value
        raise ValueError('GUI literal outside resource bounds')

    def bind(self, target, value, env):
        if isinstance(target, ast.Name) and target.id not in self.modules and not target.id.startswith('__'):
            env[target.id] = value
        elif isinstance(target, (ast.Tuple,ast.List)) and isinstance(value,(list,tuple)) and len(target.elts)==len(value):
            for child,item in zip(target.elts,value):self.bind(child,item,env)
        else:
            raise ValueError('GUI loop target must bind literal local names')

    def value(self, node, env):
        if isinstance(node, ast.Constant):
            return self.bounded(node.value)
        if isinstance(node, ast.Name) and node.id in env:
            return env[node.id]
        if isinstance(node, (ast.List, ast.Tuple)):
            values = [self.value(x, env) for x in node.elts]
            return self.bounded(tuple(values) if isinstance(node, ast.Tuple) else values)
        if isinstance(node, ast.UnaryOp):
            value = self.value(node.operand, env)
            if isinstance(node.op, ast.Not):
                return not value
            if type(value) in (int, float) and isinstance(node.op, (ast.USub, ast.UAdd)):
                return self.bounded(-value if isinstance(node.op, ast.USub) else value)
        if isinstance(node, ast.BinOp):
            a, b = self.value(node.left, env), self.value(node.right, env)
            if isinstance(node.op, ast.Add) and ((type(a) in (int, float) and type(b) in (int, float)) or type(a) is type(b) and isinstance(a, (str, list, tuple))):
                return self.bounded(a + b)
            if type(a) in (int, float) and type(b) in (int, float):
                operation = {ast.Sub: operator.sub, ast.Mult: operator.mul,
                             ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
                             ast.Mod: operator.mod}.get(type(node.op))
                if operation:
                    return self.bounded(operation(a, b))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            args = [self.value(x, env) for x in node.args]
            if node.func.id == 'range' and 1 <= len(args) <= 3 and all(type(x) is int for x in args):
                result = range(*args)
                if len(result) <= LIMIT:
                    return list(result)
            if node.func.id == 'len' and len(args) == 1 and isinstance(args[0], (str, list, tuple)):
                return len(args[0])
        raise ValueError('GUI arguments must be statically known literals')

    def call(self, node, env):
        if any(k.arg is None for k in node.keywords):
            raise ValueError('GUI keyword expansion unavailable')
        args = [self.value(x, env) for x in node.args]
        kw = {x.arg: self.value(x.value, env) for x in node.keywords}
        if len(kw) != len(node.keywords):
            raise ValueError('Duplicate GUI keyword')
        if isinstance(node.func, ast.Name) and node.func.id in self.functions:
            fn = self.functions[node.func.id]
            names = [a.arg for a in fn.args.args]
            if self.depth >= 16 or node.func.id in env.get('__stack__', ()):
                raise ValueError('Recursive GUI helpers unavailable')
            if len(args) > len(names) or set(kw) - set(names) or set(names[:len(args)]) & set(kw):
                raise ValueError('Invalid GUI helper arguments')
            local = dict(env)
            for name, default in zip(names[len(names)-len(fn.args.defaults):], fn.args.defaults):
                local[name] = self.value(default, env)
            local.update(zip(names, args)); local.update(kw)
            if any(n not in local for n in names):
                raise ValueError('Missing GUI helper argument')
            local['__stack__'] = (*env.get('__stack__', ()), node.func.id)
            self.depth += 1
            try:
                self.statements(fn.body, local)
            finally:
                self.depth -= 1
            return
        if not isinstance(node.func, ast.Attribute) or not isinstance(node.func.value, ast.Name):
            raise ValueError('Dynamic GUI calls unavailable')
        module = self.modules.get(node.func.value.id)
        method = node.func.attr
        if module=='computer' and method=='wait' and not args and not kw:
            self.output.append('pyautogui.sleep(2)');return
        if not ((module == 'pyautogui' and method in ALLOWED) or (module == 'time' and method == 'sleep') or (module == 'pyperclip' and method == 'copy')):
            raise ValueError('Non-GUI call unavailable')
        if module=='pyautogui' and method in {'scroll','hscroll','vscroll'}:
            if args and 'clicks' in kw:raise ValueError('Duplicate scroll amount')
            amount=args[0] if args else kw.get('clicks')
            if type(amount) not in (int,float) or not math.isfinite(amount):
                raise ValueError('Scroll requires an explicit finite amount')
        if method == 'sleep':
            seconds = args[0] if len(args) == 1 and not kw else kw.get('seconds') if not args and set(kw) == {'seconds'} else None
            if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds < 0:
                raise ValueError('Invalid GUI wait')
            if seconds == 0:
                self.output.append('pyautogui.sleep(0)')
            while seconds > 0:
                chunk = min(30, seconds)
                self.output.append('pyautogui.sleep(' + repr(chunk) + ')')
                seconds -= chunk
            return
        for name in ('duration', 'interval', 'pause'):
            if name in kw and (type(kw[name]) not in (int, float) or not 0 <= kw[name] <= 10):
                raise ValueError('Invalid GUI duration')
        parts = [repr(x) for x in args] + [name + '=' + repr(value) for name, value in kw.items()]
        self.output.append(module + '.' + method + '(' + ', '.join(parts) + ')')

    def statements(self, body, env):
        for node in body:
            self.visited += 1
            if self.visited > LIMIT or len(self.output) > LIMIT:
                raise ValueError('GUI program exceeds static expansion resource bounds')
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name not in {'pyautogui', 'pyperclip', 'time'}:
                        raise ValueError('Non-GUI import unavailable')
                    self.modules[alias.asname or alias.name] = alias.name
            elif isinstance(node, ast.Assign) and len(node.targets) == 1:
                target = node.targets[0]
                if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and self.modules.get(target.value.id) == 'pyautogui' and target.attr == 'FAILSAFE' and type(self.value(node.value, env)) is bool:
                    continue  # Preserve the environment's own fail-safe policy.
                if not isinstance(target, ast.Name) or target.id in self.modules or target.id.startswith('__'):
                    raise ValueError('Only local GUI literal assignments available')
                env[target.id] = self.value(node.value, env)
            elif isinstance(node, ast.FunctionDef):
                if node.decorator_list or node.args.vararg or node.args.kwarg or node.args.kwonlyargs or node.args.posonlyargs or node.name in self.modules:
                    raise ValueError('Unsupported GUI helper signature')
                self.functions[node.name] = node
            elif isinstance(node, ast.For) and not node.orelse:
                values = self.value(node.iter, env)
                if not isinstance(values, (str, list, tuple)) or len(values) > LIMIT:
                    raise ValueError('GUI loops must have a finite literal iteration set')
                for value in values:
                    self.bind(node.target,value,env)
                    self.statements(node.body, env)
            elif isinstance(node, ast.If):
                self.statements(node.body if self.value(node.test, env) else node.orelse, env)
            elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
                self.call(node.value, env)
            elif isinstance(node, ast.Pass) or isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                continue
            else:
                raise ValueError('Unsupported GUI-only statement: ' + type(node).__name__)


def normalize_code(code):
    from .protocol_normalization import normalize_gui_aliases
    code = normalize_gui_aliases(code)
    tree = ast.parse(code)
    if len(tree.body)==1 and isinstance(tree.body[0],ast.Expr) and isinstance(tree.body[0].value,ast.Dict):
        value=ast.literal_eval(tree.body[0].value)
        if value in ({'name':'computer.wait'},{'name':'computer.wait','arguments':{}},
                     {'name':'computer.wait','parameters':{}}):
            return 'pyautogui.sleep(2)'
    # Official OpenCUA handles this terminal sentinel itself.
    substantive = [n for n in tree.body if not isinstance(n, ast.Import)]
    imports_safe = all(not isinstance(n, ast.Import) or all(a.name in {'pyautogui', 'pyperclip', 'time'} for a in n.names) for n in tree.body)
    if imports_safe and len(substantive) == 1 and isinstance(substantive[0], ast.Expr) and isinstance(substantive[0].value, ast.Call) and isinstance(substantive[0].value.func, ast.Attribute) and ast.unparse(substantive[0].value.func) == 'computer.terminate':
        call = substantive[0].value
        if call.args or len(call.keywords) != 1 or call.keywords[0].arg != 'status':
            raise ValueError('Invalid terminal sentinel')
        status = ast.literal_eval(call.keywords[0].value)
        if status not in ('success', 'fail', 'failure'):
            raise ValueError('Invalid terminal sentinel')
        if status == 'failure':
            return "computer.terminate(status='fail')"
        return code
    compiler = Compiler()
    compiler.statements(tree.body, {})
    if not compiler.output:
        raise ValueError('No GUI action')
    return '\n'.join(compiler.output)


def normalize_response(text):
    # Typed GUI responses use exactly the same adapter/gate as all six arms.
    # Terminal outputs still enter the existing native verification controller.
    from .protocol_normalization import decode_object, normalize_typed_action
    from .gui_action_schema import normalize_action
    stripped = text.strip()
    if '```' not in text:
        section=re.search(r'^## Code:[ \t]*\r?\n(.+)\Z',text,re.S|re.M)
        if section:
            code=normalize_code(section.group(1).strip())
            return text[:section.start(1)]+'```python\n'+code+'\n```'
    if stripped.startswith('{') or stripped.startswith('```json'):
        value = decode_object(text)
        if 'action' in value or 'action_type' in value:
            if 'action' in value and set(value)-{'action','reason','description'}:
                raise ValueError('typed response has additional deliverable fields; use native answer protocol')
            action = normalize_typed_action(value)['action']
            if action['type']=='gui':
                code = normalize_action(action['code'])[0]
            elif action['type']=='wait':
                code = 'computer.wait()'
            else:
                code = 'computer.terminate(status='+repr('success' if action['type']=='done' else 'fail')+')'
            return '```python\n'+code+'\n```'
    pattern = r'(```(?:python|py|code)?[ \t]*\n)(.*?)(```)'
    def block(m):
        code=m.group(2)
        tree=ast.parse(code)
        if len(tree.body)==1 and isinstance(tree.body[0],ast.Expr) and isinstance(tree.body[0].value,ast.Call):
            call=tree.body[0].value
            if ast.unparse(call.func)=='computer.terminate' and not call.args and len(call.keywords)==2 and {k.arg for k in call.keywords}=={'status','answer'}:
                fields={k.arg:ast.literal_eval(k.value) for k in call.keywords}
                marker='FINAL_ANSWER_JSON:'
                if marker not in text:raise ValueError('Put the answer in FINAL_ANSWER_JSON and use terminate with status only')
                artifact,_=json.JSONDecoder().raw_decode(text.rsplit(marker,1)[1].lstrip())
                from .answer_artifact import proposed_answer
                clean=proposed_answer(text)
                values=clean.get('retrieved_data') if clean else None
                supplied=fields['answer']
                representations=[supplied]
                if isinstance(supplied,str):
                    try:representations.append(json.loads(supplied))
                    except ValueError:pass
                # Equivalent JSON envelope/list/scalar forms are wire-format
                # variants. Preserve the original deliverable and reject conflicts.
                candidates=[artifact,clean,values]+(values if isinstance(values,list) and len(values)==1 else [])
                canonical=lambda value:json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'))
                if not (clean and clean['status']=='SUCCESS' and fields['status']=='success' and
                        any(canonical(item)==canonical(value) for item in representations for value in candidates)):
                    raise ValueError('Terminal answer conflicts with FINAL_ANSWER_JSON; repair the answer explicitly')
                code='computer.terminate(status="success")'
        return m.group(1)+normalize_code(code)+'\n'+m.group(3)
    return re.sub(pattern,block,text,flags=re.S)


def validate_actions(actions, max_calls=20):
    if not isinstance(actions, list) or not actions:
        raise ValueError('Empty GUI action list')
    if actions in (['WAIT'], ['DONE'], ['FAIL']):
        return actions
    output = []
    for code in actions:
        lines = normalize_code(code).splitlines()
        # RPC-sized batches preserve every requested action and wait.
        for offset in range(0, len(lines), max_calls):
            output.append('\n'.join(lines[offset:offset + max_calls]))
    actions[:] = output
    return actions
