"""Translate Gemini visual action coordinates before native action validation."""
import ast
import base64
import json
import re
import struct
import time


CONTRACT = (
    "For the current screenshot, express every click or hover location as integer x,y "
    "on a 0 to 1000 grid on each axis (left/top 0, right/bottom 1000). "
    "The client converts this grid to screenshot pixels. This overrides any pixel-unit "
    "wording for the action you return. Keep the required action syntax."
)


def pixels(x, y, width, height):
    if any(type(v) is not int or not 0 <= v <= 1000 for v in (x, y)):
        raise ValueError("Expected Gemini grid coordinates in [0,1000]")
    return tuple(min(size - 1, (value * size + 500) // 1000)
                 for value, size in ((x, width), (y, height)))


def visual_call(complete, role, payload, log):
    messages = payload["messages"]
    image_part = next((part for message in reversed(messages)
                       if message["role"] == "user" and isinstance(message["content"], list)
                       for part in reversed(message["content"]) if part.get("type") == "image_url"), None)
    if image_part is None:
        return complete(role, payload)
    uri = image_part["image_url"]["url"]
    if not uri.startswith("data:image/png;base64,"):
        raise ValueError("Gemini action requires a PNG screenshot")
    header = base64.b64decode(uri.split(",", 1)[1][:32], validate=True)
    if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError("Invalid screenshot header")
    width, height = struct.unpack(">II", header[16:24])
    last = next(m for m in reversed(messages) if m["role"] == "user")
    parts = last["content"]
    if isinstance(parts, str):
        parts = [{"type":"text", "text":parts}]
    messages = [dict(m, content=[*parts, {"type":"text", "text":CONTRACT}]) if m is last else m for m in messages]
    raw = complete(role, dict(payload, messages=messages))
    def mapped(x, y):
        px, py = pixels(x, y, width, height)
        with log.open("a") as out:
            print(json.dumps(dict(at=time.time(),role=role,grid=[x,y],pixel=[px,py],
                                  viewport=[width,height])),file=out)
        return px, py

    stripped = raw.strip()
    fenced = re.fullmatch(r"```[^\n`]*\n(.*?)\n?```", stripped, re.S)
    try:
        value = json.loads(fenced[1] if fenced else stripped)
    except ValueError:
        value = None
    if isinstance(value, dict):
        action = value.get("action", value)
        if isinstance(action, dict) and action.get("type") in ("click", "hover"):
            action["x"], action["y"] = mapped(action["x"], action["y"])
            return json.dumps(value, ensure_ascii=False)
        return raw

    def convert_code(match):
        code = match["code"].strip()
        try:
            call = ast.parse(code, mode="eval").body
        except SyntaxError:
            return match[0]
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                and isinstance(call.func.value, ast.Name) and call.func.value.id == "pyautogui"
                and call.func.attr in ("click", "moveTo")):
            return match[0]
        coords = dict(zip(("x", "y"), call.args[:2]))
        for key in call.keywords:
            if key.arg in ("x", "y"):
                if key.arg in coords:
                    return match[0]
                coords[key.arg] = key.value
        if set(coords) != {"x", "y"}:
            return match[0]
        nodes = [coords["x"], coords["y"]]
        if not all(isinstance(v, ast.Constant) for v in nodes):
            return match[0]
        x, y = mapped(nodes[0].value, nodes[1].value)
        # AST offsets are UTF-8 bytes. Replace only the two numeric literals.
        lines = code.encode().splitlines(keepends=True)
        offsets = [0]
        for line in lines:
            offsets.append(offsets[-1] + len(line))
        spans = [(offsets[n.lineno-1]+n.col_offset, offsets[n.end_lineno-1]+n.end_col_offset, v)
                 for n, v in zip(nodes, (x, y))]
        encoded = code.encode()
        for start, end, value in sorted(spans, reverse=True):
            encoded = encoded[:start] + str(value).encode() + encoded[end:]
        return match["open"] + encoded.decode() + "\n" + match["close"]

    return re.sub(r"(?P<open>^```(?:python|code|py)?[ \t]*\r?\n)(?P<code>[^`]*?)(?P<close>^```|\Z)",
                  convert_code, raw, flags=re.MULTILINE | re.IGNORECASE)
