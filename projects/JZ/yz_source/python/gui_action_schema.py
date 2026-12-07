"""Normalize one bounded literal GUI call without executing generated code.

This module deliberately owns the new baseline's complete action language.
No legacy agent, compiler, terminal sentinel, or arbitrary Python is loaded.
"""

import ast
import math
from .protocol_normalization import normalize_gui_aliases


_SIGNATURES = {
    "click": ("x", "y", "clicks", "interval", "button", "duration"),
    "doubleClick": ("x", "y", "interval", "button", "duration"),
    "moveTo": ("x", "y", "duration"),
    "dragTo": ("x", "y", "duration", "button"),
    "press": ("keys", "presses", "interval"),
    "write": ("message", "interval"),
    "scroll": ("clicks", "x", "y"),
    "sleep": ("seconds",),
    "copy": ("text",),
}
_KEY_NAMES = frozenset((
    "enter", "return", "tab", "space", "backspace", "delete", "del", "insert",
    "esc", "escape", "up", "down", "left", "right", "home", "end", "pageup", "pagedown",
    "shift", "shiftleft", "shiftright", "ctrl", "ctrlleft", "ctrlright",
    "alt", "altleft", "altright", "win", "winleft", "winright", "command", "option",
    "capslock", "numlock", "scrolllock", "printscreen", "pause", "apps", "menu",
    "volumeup", "volumedown", "volumemute",
) + tuple("f" + str(number) for number in range(1, 25)))


def _integer(value, lower, upper, field):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(field + " must be an integer in [" + str(lower) + ", " + str(upper) + "]")


def _seconds(value, field):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 2:
        raise ValueError(field + " must be finite and in [0, 2] seconds")


def _text(value, field, ascii_only=False):
    if not isinstance(value, str) or not 1 <= len(value) <= 2000 or "\x00" in value:
        raise ValueError(field + " must contain 1..2000 characters without NUL")
    if ascii_only and (not value.isascii() or any(ord(ch) < 32 and ch not in "\n\r\t" for ch in value)):
        raise ValueError("write accepts ordinary ASCII text; use pyperclip.copy for Unicode")


def _key(value):
    if not isinstance(value, str) or not (
        len(value) == 1 and 32 <= ord(value) <= 126 or value in _KEY_NAMES
    ):
        raise ValueError("unsupported literal keyboard key")


def _arguments(call, method):
    signature = _SIGNATURES[method]
    if len(call.args) > len(signature):
        raise ValueError("too many positional arguments for " + method)
    try:
        values = {name: ast.literal_eval(node) for name, node in zip(signature, call.args)}
        for keyword in call.keywords:
            if keyword.arg is None or keyword.arg not in signature or keyword.arg in values:
                raise ValueError("unknown, expanded, or duplicate GUI keyword")
            values[keyword.arg] = ast.literal_eval(keyword.value)
    except (SyntaxError, TypeError, MemoryError, RecursionError) as error:
        raise ValueError("GUI arguments must be bounded literals") from error
    return values


def _coordinates(values, required=False):
    present = ("x" in values, "y" in values)
    if present[0] != present[1] or required and not all(present):
        raise ValueError("GUI coordinates require both x and y")
    for name in ("x", "y"):
        if name in values:
            _integer(values[name], 0, 19999, name)


def _canonical(module, method, values, positional=()):
    parts = [repr(values[name]) for name in positional]
    parts.extend(name + "=" + repr(values[name]) for name in _SIGNATURES[method]
                 if name in values and name not in positional)
    return [module + "." + method + "(" + ", ".join(parts) + ")"]


def normalize_action(code):
    """Return exactly one canonical GUI command in a list, or raise ValueError.

    Allowed operations have literal arguments, bounded repetition, and at most
    two seconds of explicitly requested waiting. Terminal outcomes use the
    caller's typed protocol and cannot be smuggled through this action language.
    """
    if not isinstance(code, str) or not code.strip() or len(code) > 20000:
        raise ValueError("GUI action must be a nonempty code string of at most 20000 characters")
    try:
        tree = ast.parse(normalize_gui_aliases(code).strip(), mode="exec")
    except (SyntaxError, MemoryError, RecursionError) as error:
        raise ValueError("invalid literal GUI action") from error
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.Expr) or not isinstance(tree.body[0].value, ast.Call):
        raise ValueError("exactly one literal GUI call is required")
    call = tree.body[0].value
    if (not isinstance(call.func, ast.Attribute) or not isinstance(call.func.value, ast.Name)
            or any(isinstance(arg, ast.Starred) for arg in call.args)):
        raise ValueError("dynamic GUI calls and argument expansion are unavailable")
    module, method = call.func.value.id, call.func.attr
    if module == "pyautogui" and method == "hotkey":
        if not 1 <= len(call.args) <= 5 or len(call.keywords) > 1:
            raise ValueError("hotkey requires 1..5 literal keys and optional interval")
        try:
            keys = [ast.literal_eval(arg) for arg in call.args]
            for key in keys:
                _key(key)
            interval = 0
            if call.keywords:
                if call.keywords[0].arg != "interval":
                    raise ValueError("hotkey only accepts interval keyword")
                interval = ast.literal_eval(call.keywords[0].value)
            _seconds(interval, "interval")
        except (SyntaxError, TypeError, MemoryError, RecursionError) as error:
            raise ValueError("hotkey arguments must be bounded literals") from error
        if interval * 2 * len(keys) > 2:
            raise ValueError("hotkey total interval exceeds 2 seconds")
        parts = [repr(key) for key in keys]
        if call.keywords:
            parts.append("interval=" + repr(interval))
        return ["pyautogui.hotkey(" + ", ".join(parts) + ")"]
    if not ((module == "pyautogui" and method in _SIGNATURES and method != "copy")
            or (module == "pyperclip" and method == "copy")):
        raise ValueError("unsupported GUI module or method")
    values = _arguments(call, method)
    if method in {"click", "doubleClick", "moveTo", "dragTo", "scroll"}:
        _coordinates(values, required=method in {"moveTo", "dragTo"})
    for name in ("duration", "interval", "seconds"):
        if name in values:
            _seconds(values[name], name)
    if "button" in values and values["button"] not in ("left", "right", "middle"):
        raise ValueError("button must be left, right, or middle")
    if method in {"click", "doubleClick"}:
        count = values.get("clicks", 2 if method == "doubleClick" else 1)
        _integer(count, 1, 2, "clicks")
        if values.get("duration", 0) + values.get("interval", 0) * count > 2:
            raise ValueError("click total duration exceeds 2 seconds")
    elif method == "press":
        keys = values.get("keys")
        key_list = keys if isinstance(keys, list) else [keys]
        if not 1 <= len(key_list) <= 5:
            raise ValueError("press requires 1..5 keys")
        for key in key_list:
            _key(key)
        repetitions = values.get("presses", 1)
        _integer(repetitions, 1, 5, "presses")
        if repetitions * len(key_list) > 5:
            raise ValueError("press may dispatch at most 5 keys")
        if values.get("interval", 0) * repetitions > 2:
            raise ValueError("press total interval exceeds 2 seconds")
        return _canonical(module, method, values, ("keys",))
    elif method == "write":
        _text(values.get("message"), "message", ascii_only=True)
        if values.get("interval", 0) * len(values["message"]) > 2:
            raise ValueError("write total interval exceeds 2 seconds")
        return _canonical(module, method, values, ("message",))
    elif method == "scroll":
        _integer(values.get("clicks"), -10, 10, "scroll clicks")
        if values["clicks"] == 0:
            raise ValueError("scroll must move at least one click")
        return _canonical(module, method, values, ("clicks",))
    elif method == "sleep":
        if "seconds" not in values:
            raise ValueError("sleep requires seconds")
        return _canonical(module, method, values, ("seconds",))
    elif method == "copy":
        _text(values.get("text"), "clipboard text")
        return _canonical(module, method, values, ("text",))
    return _canonical(module, method, values)
