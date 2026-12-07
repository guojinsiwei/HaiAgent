"""Extract route witnesses from already lowered native code, never model prose.

This parser does not run code, normalize a different program, or infer UI effects.
The bridge replaces any caller-supplied operations with this native trace.
"""
import ast
from .gui_normalize import ALLOWED


def action_operations(actions):
    if actions in (['WAIT'], ['DONE'], ['FAIL']):
        return [] if actions != ['WAIT'] else [{'op': 'sleep', 'args': [], 'kwargs': {}}]
    result = []
    for code in actions:
        for statement in ast.parse(code).body:
            if isinstance(statement, ast.Import):
                if any(a.name not in ('pyautogui', 'pyperclip', 'time') or a.asname for a in statement.names):
                    raise ValueError('Route trace needs canonical GUI imports')
                continue
            if not (isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call)):
                raise ValueError('Route trace needs lowered native GUI calls')
            call = statement.value
            if not (isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name)):
                raise ValueError('Route trace needs direct GUI calls')
            module, name = call.func.value.id, call.func.attr
            if not (module == 'pyautogui' and name in ALLOWED or
                    module == 'pyperclip' and name == 'copy' or module == 'time' and name == 'sleep'):
                raise ValueError('Unsupported native route operation')
            args = [ast.literal_eval(arg) for arg in call.args]
            if any(k.arg is None for k in call.keywords):
                raise ValueError('Dynamic route arguments are forbidden')
            kwargs = {k.arg: ast.literal_eval(k.value) for k in call.keywords}
            op = 'clipboard' if module == 'pyperclip' else 'type' if name in ('write', 'typewrite') else name
            # Exact semantic keyboard/text arguments; duration/interval do not
            # create a new behavior. Pointer coordinates stay available for audit.
            fields = {'type': ('message',), 'press': ('keys',), 'keyDown': ('key',),
                      'keyUp': ('key',), 'clipboard': ('text',)}
            if op in fields:
                args = [args[0] if args else kwargs.get(fields[op][0])]
            elif op in ('scroll', 'hscroll', 'vscroll') and not args:
                args = [kwargs.get('clicks')]
            elif op in ('click','doubleClick','tripleClick','rightClick','middleClick','moveTo','dragTo','mouseDown','mouseUp') and not args and any(k in kwargs for k in ('x', 'y')):
                args = [kwargs.get('x'), kwargs.get('y')]
            result.append({'op': op, 'args': args, 'kwargs': kwargs})
            if len(result) > 128:
                raise ValueError('Route trace exceeds 128 native operations per batch')
    return result
