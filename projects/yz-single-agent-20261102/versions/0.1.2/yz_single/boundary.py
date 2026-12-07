"""Conservative checks for common GUI-mediated shell/code execution.

Literal GUI syntax alone cannot distinguish a text field from a shell. These
checks block common command entry/launch patterns; screenshot-level intent still
requires observation audit and the same GUI-only policy in the agent prompt.
"""
import ast
import re

COMMAND = re.compile(r'(?im)(?:^|[;&|\n])\s*(?:sudo\s+)?(?:'
    r'(?:wget|curl)\s+(?:-\S+|https?://)|'
    r'(?:bash|sh|zsh|powershell|pwsh|cmd(?:\.exe)?)\s+(?:-|/c\b|\S+\.sh\b)|'
    r'python[\d.]*\s+(?:-c\b|-m\b|\S+\.py\b)|node\s+(?:-e\b|\S+\.js\b)|'
    r'pip[\d.]*\s+(?:install|uninstall|download)\b|git\s+(?:clone|pull|push|checkout|status)\b|'
    r'apt(?:-get)?\s+(?:install|update|remove)\b|gimp\s+-|ls\s+-|cd\s+(?:/|~|\.\.)|'
    r'echo\s+[^\n]*[>|])')
PLAN = re.compile(r'(?i)\b(?:wget|curl|script-fu|devtools|developer console|javascript injection)\b|\b(?:via|using|use|open|launch|in)\s+(?:the\s+)?(?:terminal|shell|command.line|console)\b')


def validate_boundary(semantic, actions):
    for route in semantic['routes']:
        if route['status'] in ('candidate', 'active'):
            if any(PLAN.search(s) for s in [route['description'], *route['steps']]):
                raise ValueError('GUI-only boundary: route proposes shell/code execution')
    if actions in (['WAIT'], ['DONE'], ['FAIL']):
        return
    for code in actions:
        for node in ast.walk(ast.parse(code)):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            method = node.func.attr
            args = [ast.literal_eval(v) for v in node.args]
            kwargs = {v.arg: ast.literal_eval(v.value) for v in node.keywords}
            if method in ('write', 'typewrite', 'copy'):
                value = args[0] if args else kwargs.get('message', kwargs.get('text', ''))
                if isinstance(value, str) and COMMAND.search(value):
                    raise ValueError('GUI-only boundary: command text entry')
            if method == 'hotkey':
                keys = {str(k).lower() for k in args}
                if {'ctrl', 'alt', 't'} <= keys or keys in ({'win', 'r'}, {'ctrl', 'shift', 'j'}, {'ctrl', 'shift', 'i'}):
                    raise ValueError('GUI-only boundary: shell/developer-tool shortcut')
