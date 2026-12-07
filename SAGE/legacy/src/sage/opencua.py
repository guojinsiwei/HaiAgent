"""OpenCUA inference through the upstream vLLM chat interface."""
from __future__ import annotations

import ast
import base64
from io import BytesIO
import math
import re

from PIL import Image

from .types import Action, Reply, Usage


# Each 28x28 cell maps to one merged Qwen2.5-VL visual patch.
DEFAULT_IMAGE_PIXELS = 768 * 28**2
_PATCH = 28
_SOLVE = """Reply with one code block containing just the next GUI action. After it runs you get a fresh screenshot.
Use pyautogui.click(x,y), doubleClick, rightClick, moveTo, scroll(clicks[,x,y]),
hscroll, write(text), press(key), or hotkey(*keys). Use the pyautogui prefix for each.
Coordinates are integer pixels of the displayed image. For a drag, use moveTo then
dragTo in the same block. Use computer.wait() for a short pause, or
computer.terminate(status="success", answer="...") with the requested answer when complete.
Use only the visible screen and recorded observations as evidence."""
_REVIEW = "Review the GUI task using the visible evidence. Follow the requested response format."


def _model_size(size: tuple[int, int], limit: int) -> tuple[int, int]:
    if type(limit) is not int or not 3136 <= limit <= 12845056:
        raise ValueError("max_image_pixels must be between 3136 and 12845056")
    w, h = size
    if max(w, h) / min(w, h) > 200:
        raise ValueError("image aspect ratio exceeds OpenCUA's 200:1 limit")
    # Send an image already on the processor's native grid to avoid a second resize.
    scale = min(1.0, math.sqrt(limit / (w * h)))
    if w * h < 3136:
        scale = math.sqrt(3136 / (w * h))
    cols = max(1, round(w * scale / _PATCH))
    rows = max(1, round(h * scale / _PATCH))
    cells = limit // _PATCH**2
    if cols * rows > cells:
        if cols >= rows:
            cols = max(1, cells // rows)
        else:
            rows = max(1, cells // cols)
    if cols * rows < 4:
        if w >= h:
            cols = math.ceil(4 / rows)
        else:
            rows = math.ceil(4 / cols)
    cols = min(cols, 200 * rows)
    rows = min(rows, 200 * cols)
    return cols * _PATCH, rows * _PATCH


def _image_url(screenshot: bytes, limit: int) -> str:
    with Image.open(BytesIO(screenshot)) as source:
        size = _model_size(source.size, limit)
        frame = source.convert("RGB")
        if frame.size != size:
            frame = frame.resize(size, Image.Resampling.LANCZOS)
        encoded = BytesIO()
        frame.save(encoded, format="PNG")
    return "data:image/png;base64," + base64.b64encode(encoded.getvalue()).decode("ascii")


class OpenCUAClient:
    """Use a served OpenCUA-7B/32B checkpoint with its default image processor."""

    def __init__(self, *, base_url: str, model: str, api_key: str,
                 max_image_pixels: int = DEFAULT_IMAGE_PIXELS, timeout: float = 60,
                 client=None):
        _model_size((56, 56), max_image_pixels)
        if client is None:
            from openai import OpenAI

            client = OpenAI(base_url=base_url, api_key=api_key, max_retries=0, timeout=timeout)
        self.client = client
        self.model = model
        self.max_image_pixels = max_image_pixels

    def close(self):
        self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _complete(self, system: str, prompt: str, screenshot: bytes, max_tokens: int,
                  *, prior: bytes | None = None) -> Reply:
        content = []
        if prior is not None:
            content.extend([{"type": "text", "text": "Earlier evidence frame:"},
                            {"type": "image_url", "image_url": {"url": _image_url(prior, self.max_image_pixels)}},
                            {"type": "text", "text": "Current screen:"}])
        content.extend([{"type": "image_url", "image_url": {"url": _image_url(screenshot, self.max_image_pixels)}},
                        {"type": "text", "text": prompt}])
        response = self.client.chat.completions.create(
            model=self.model, max_tokens=max_tokens, temperature=0,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": content}],
        )
        usage = getattr(response, "usage", None)
        counts = Usage(getattr(usage, "prompt_tokens", None), getattr(usage, "completion_tokens", None))
        # Keep usage for refusals and truncation, including those ending in a plausible action.
        choice = response.choices[0] if response.choices else None
        text = choice.message.content if choice and choice.finish_reason == "stop" else ""
        return Reply(text if isinstance(text, str) else "", counts)

    def predict(self, goal: str, screenshot: bytes, context: str, *, max_tokens: int) -> Reply:
        prompt = f"Task: {goal}\nRecent observations and route: {context}"
        return self._complete(_SOLVE, prompt, screenshot, max_tokens)

    def review(self, prompt: str, screenshot: bytes, *, max_tokens: int) -> Reply:
        return self._complete(_REVIEW, prompt, screenshot, max_tokens)

    def review_evidence(self, prompt: str, current: bytes, prior: bytes, *, max_tokens: int) -> Reply:
        return self._complete(_REVIEW, prompt, current, max_tokens, prior=prior)

    def action(self, text: str, screenshot: bytes) -> Action:
        return parse_action(text, screenshot, max_image_pixels=self.max_image_pixels)


def _constant(node):
    if isinstance(node, ast.Constant) and type(node.value) in (str, float, int):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) and isinstance(node.operand, ast.Constant):
        if type(node.operand.value) in (float, int):
            return -node.operand.value
    raise ValueError("action arguments must be literal numbers or strings")


def _call(statement):
    node = statement.value if isinstance(statement, ast.Expr) else None
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        raise ValueError("expected a GUI action call")
    if not isinstance(node.func.value, ast.Name) or node.func.value.id not in ("computer", "pyautogui"):
        raise ValueError("unknown GUI action namespace")
    name = f"{node.func.value.id}.{node.func.attr}"
    args = [_constant(arg) for arg in node.args]
    kwargs = {}
    for kw in node.keywords:
        if kw.arg is None or kw.arg in kwargs:
            raise ValueError("unexpected or repeated keyword")
        kwargs[kw.arg] = _constant(kw.value)
    return name, args, kwargs


def _bind(args, kwargs, fields: str):
    names = fields.split()
    if len(args) > len(names):
        raise ValueError("too many action arguments")
    values = dict(zip(names, args))
    if set(kwargs) - set(names) or values.keys() & kwargs.keys():
        raise ValueError("duplicate or unknown action argument")
    return values | kwargs


def _text(value, label):
    if not isinstance(value, str):
        raise ValueError(f"{label} must be text")
    return value


def parse_action(text: str, screenshot: bytes, *, max_image_pixels: int = DEFAULT_IMAGE_PIXELS) -> Action:
    """Translate one literal OpenCUA action to SAGE coordinates without evaluating Python."""
    text = text.strip()
    if "```" in text:
        blocks = re.findall(r"^`{3}(?:python|code)?[ \t]*\r?\n(.*?)^`{3}[ \t]*\r?$",
                            text, re.MULTILINE | re.DOTALL | re.IGNORECASE)
        if len(blocks) != 1 or text.count("```") != 2:
            raise ValueError("expected exactly one complete action block")
        text = blocks[0].strip()
    # The interpreter never executes model code. This common standalone preamble
    # does not change the meaning of a fully qualified GUI action.
    first_line, newline, rest = text.partition("\n")
    if newline and first_line.strip() == "import pyautogui":
        text = rest
    try:
        statements = ast.parse(text).body
    except (SyntaxError, RecursionError) as exc:
        raise ValueError("invalid GUI action syntax") from exc
    if len(statements) not in (1, 2):
        raise ValueError("expected one GUI action")
    with Image.open(BytesIO(screenshot)) as source:
        width, height = source.size
    mw, mh = _model_size((width, height), max_image_pixels)

    def point(values):
        x, y = values.get("x"), values.get("y")
        if type(x) is not int or type(y) is not int or not (0 <= x < mw and 0 <= y < mh):
            raise ValueError("coordinates must be integer pixels within the model image")
        return {"x": x * width // mw, "y": y * height // mh}

    name, args, kwargs = _call(statements[0])
    if len(statements) == 2:
        second, end_args, end_kwargs = _call(statements[1])
        if (name, second) != ("pyautogui.moveTo", "pyautogui.dragTo"):
            raise ValueError("multiple GUI actions: send only the next action; only moveTo + dragTo forms one drag")
        start = point(_bind(args, kwargs, "x y"))
        end = point(_bind(end_args, end_kwargs, "x y"))
        return Action("drag", {**start, "to_x": end["x"], "to_y": end["y"]})

    if name == "computer.wait":
        _bind(args, kwargs, "")
        return Action("wait", {"seconds": 1})
    if name == "computer.terminate":
        values = _bind(args, kwargs, "status answer")
        answer = _text(values.get("answer", ""), "answer")
        if values.get("status") == "success":
            return Action("done", {"answer": answer})
        if values.get("status") in ("fail", "failure"):
            return Action("fail", {"reason": answer or "model reported failure"})
        raise ValueError("invalid completion status")
    clicks = {"pyautogui.doubleClick": "double_click", "pyautogui.rightClick": "right_click",
              "pyautogui.moveTo": "move"}
    if name == "pyautogui.click":
        button = kwargs.pop("button", "left")
        count = kwargs.pop("clicks", 1)
        variants = {("left", 1): "click", ("left", 2): "double_click", ("right", 1): "right_click"}
        if type(count) is not int or (button, count) not in variants:
            raise ValueError("unsupported click button or count")
        return Action(variants[button, count], point(_bind(args, kwargs, "x y")))
    if name in clicks:
        return Action(clicks[name], point(_bind(args, kwargs, "x y")))
    if name in ("pyautogui.scroll", "pyautogui.hscroll"):
        values = _bind(args, kwargs, "clicks x y")
        count = values.get("clicks")
        if type(count) is not int:
            raise ValueError("scroll count must be an integer")
        target = point(values) if "x" in values or "y" in values else {}
        # A positive PyAutoGUI vertical wheel notch scrolls up; DOM deltas point down.
        dx, dy = (0, -120 * count) if name == "pyautogui.scroll" else (120 * count, 0)
        return Action("scroll", {"dx": dx, "dy": dy, **target})
    if name in ("pyautogui.write", "pyautogui.typewrite"):
        values = _bind(args, kwargs, "message")
        return Action("type", {"text": _text(values.get("message"), "message")})
    if name == "pyautogui.press":
        values = _bind(args, kwargs, "keys")
        return Action("press", {"key": _text(values.get("keys"), "key")})
    if name == "pyautogui.hotkey" and args and not kwargs:
        return Action("hotkey", {"keys": [_text(key, "key") for key in args]})
    raise ValueError(f"unsupported GUI action: {name}")
