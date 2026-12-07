"""GLM client for full-resolution SAGE inputs in the shared comparison profile."""
import ast
import base64
import json
import math
from io import BytesIO
import re

from PIL import Image

from sage import opencua
from sage.types import Action, Reply, Usage


def native_action(text, frame):
    """Validate a proposed sequence, then return its first action for fresh observation."""
    blocks = re.findall(r"```[^\n]*\n(.*?)```", text, re.S)
    if "```" in text and len(blocks) * 2 != text.count("```"):
        raise ValueError("incomplete action block")
    if not blocks:
        # Extract only standalone action lines, retaining full literal arguments.
        try:
            ast.parse(text)
            blocks = [text]
        except SyntaxError:
            blocks = ["\n".join(line for line in text.splitlines()
                                if re.match(r"\s*(?:pyautogui\.|computer\.|time\.sleep\(|import )", line))]
    actions = []
    for block in blocks:
        block = block.strip()
        if block.startswith("{"):
            data = json.loads(block)
            if not isinstance(data, dict):
                raise ValueError("expected a JSON action object")
            if set(data) == {"kind", "args"}:
                action = Action(data["kind"], data["args"])
            elif set(data) == {"action_type", "parameters"} and data["action_type"] == "scroll":
                p = data["parameters"]
                if set(p) - {"direction", "point", "magnitude_pixels", "bbox"}:
                    raise ValueError("unknown scroll fields")
                magnitude = p["magnitude_pixels"]
                if isinstance(magnitude, str) and magnitude.isdecimal():
                    magnitude = int(magnitude)
                if type(magnitude) is not int or magnitude < 0:
                    raise ValueError("invalid scroll magnitude")
                directions = {"down": (0, magnitude), "up": (0, -magnitude),
                              "left": (-magnitude, 0), "right": (magnitude, 0)}
                if p.get("direction") not in directions or len(p.get("point", [])) != 2:
                    raise ValueError("invalid scroll direction or point")
                dx, dy = directions[p["direction"]]
                x, y = p["point"]
                action = Action("scroll", dict(dx=dx, dy=dy, x=x, y=y))
            else:
                raise ValueError("unknown JSON action")
            with Image.open(BytesIO(frame)) as image:
                for key, size in (("x", image.width), ("y", image.height),
                                  ("to_x", image.width), ("to_y", image.height)):
                    if key in action.args and not 0 <= action.args[key] < size:
                        raise ValueError("coordinates outside screenshot")
            actions.append(action)
            continue
        try:
            nodes = ast.parse(block).body
        except SyntaxError as exc:
            raise ValueError("invalid GUI action syntax") from exc
        calls = []
        for node in nodes:
            if isinstance(node, ast.Import) and all(a.name in {"pyautogui", "time"} and a.asname is None for a in node.names):
                continue
            if (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
                    and isinstance(node.value.func, ast.Attribute)
                    and ast.unparse(node.value.func) == "time.sleep"):
                values = opencua._bind([opencua._constant(a) for a in node.value.args], {}, "seconds")
                if node.value.keywords:
                    raise ValueError("unsupported sleep keywords")
                actions.append(Action("wait", values))
                calls.clear()
                continue
            name, args, kw = opencua._call(node)
            for timing in ({"interval"} if name in {"pyautogui.write", "pyautogui.typewrite"}
                           else {"duration"} if name in {"pyautogui.moveTo", "pyautogui.dragTo"} else set()):
                if timing in kw:
                    value = kw.pop(timing)
                    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 10:
                        raise ValueError("invalid GUI timing")
            # Rebuild only literal calls after validation. Never execute model code.
            code = name + "(" + ",".join([repr(a) for a in args] + [f"{k}={v!r}" for k, v in kw.items()]) + ")"
            if name == "pyautogui.dragTo" and calls and calls[-1].startswith("pyautogui.moveTo("):
                actions[-1] = _single_action(calls[-1] + "\n" + code, frame)
            else:
                actions.append(_single_action(code, frame))
            calls.append(code)
    if not actions:
        raise ValueError("no supported GUI action")
    if len(actions) > 1 and any(a.kind in {"done", "fail"} for a in actions):
        raise ValueError("terminal mixed with GUI actions")
    return actions[0]


def _single_action(text, frame):
    """Keep screenshot-pixel positions exact; delegate nonspatial actions to OpenCUA."""
    code = text.strip()
    if "```" in code:
        blocks = re.findall(r"^`{3}(?:python|code)?[ \t]*\r?\n(.*?)^`{3}[ \t]*\r?$", code, re.M | re.S | re.I)
        if len(blocks) != 1 or code.count("```") != 2:
            raise ValueError("expected exactly one complete action block")
        code = blocks[0].strip()
    head, sep, rest = code.partition("\n")
    if sep and head.strip() == "import pyautogui":
        code = rest
    try:
        statements = ast.parse(code).body
    except (SyntaxError, RecursionError) as exc:
        raise ValueError("invalid GUI action syntax") from exc
    if len(statements) not in (1, 2):
        raise ValueError("expected one GUI action")
    name, args, kw = opencua._call(statements[0])
    with Image.open(BytesIO(frame)) as image:
        width, height = image.size

    def point(values):
        x, y = values.get("x"), values.get("y")
        if type(x) is not int or type(y) is not int or not (0 <= x < width and 0 <= y < height):
            raise ValueError("coordinates must be integer pixels within the model image")
        return dict(x=x, y=y)

    if len(statements) == 2:
        end, end_args, end_kw = opencua._call(statements[1])
        if (name, end) != ("pyautogui.moveTo", "pyautogui.dragTo"):
            raise ValueError("multiple GUI actions: send only the next action")
        start = point(opencua._bind(args, kw, "x y"))
        finish = point(opencua._bind(end_args, end_kw, "x y"))
        return Action("drag", {**start, "to_x": finish["x"], "to_y": finish["y"]})
    if name == "pyautogui.click":
        button, clicks = kw.pop("button", "left"), kw.pop("clicks", 1)
        variants = {("left", 1): "click", ("left", 2): "double_click", ("right", 1): "right_click"}
        if type(clicks) is not int or (button, clicks) not in variants:
            raise ValueError("unsupported click button or count")
        return Action(variants[button, clicks], point(opencua._bind(args, kw, "x y")))
    kinds = {"pyautogui.moveTo": "move", "pyautogui.rightClick": "right_click",
             "pyautogui.doubleClick": "double_click"}
    if name in kinds:
        return Action(kinds[name], point(opencua._bind(args, kw, "x y")))
    if name in ("pyautogui.scroll", "pyautogui.hscroll"):
        values = opencua._bind(args, kw, "clicks x y")
        count = values.get("clicks")
        if type(count) is not int:
            raise ValueError("scroll count must be an integer")
        target = point(values) if "x" in values or "y" in values else {}
        dx, dy = (0, -120 * count) if name == "pyautogui.scroll" else (120 * count, 0)
        return Action("scroll", {"dx": dx, "dy": dy, **target})
    return opencua.parse_action(text, frame)


class OpenCUAClient(opencua.OpenCUAClient):
    def __init__(self, *, base_url, api_key, profile=None, client=None):
        from .profile import PROFILE

        profile = profile or PROFILE
        super().__init__(base_url=base_url, api_key=api_key, model=profile.model,
                         timeout=profile.request_timeout, client=client)
        self.profile = profile

    def _image(self, png, detail):
        if not png.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("expected a native PNG screenshot")
        spec = {"url": "data:image/png;base64," + base64.b64encode(png).decode("ascii")}
        if detail is not None:
            spec["detail"] = detail
        return {"type": "image_url", "image_url": spec}

    def _complete(self, system, prompt, screenshot, max_tokens, *, prior=None):
        if max_tokens != self.profile.output_tokens:
            raise ValueError("output cap differs from the comparison profile")
        detail = self.profile.solver_image_detail if system == opencua._SOLVE else self.profile.review_image_detail
        content = []
        if prior is not None:
            content.extend([{"type": "text", "text": "Earlier evidence frame:"}, self._image(prior, detail),
                            {"type": "text", "text": "Current screen:"}])
        content.extend([self._image(screenshot, detail), {"type": "text", "text": prompt}])
        response = self.client.chat.completions.create(
            model=self.model, max_tokens=max_tokens, temperature=0, reasoning_effort=self.profile.reasoning_effort,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": content}])
        usage = getattr(response, "usage", None)
        counts = Usage(getattr(usage, "prompt_tokens", None), getattr(usage, "completion_tokens", None))
        choice = response.choices[0] if response.choices else None
        text = choice.message.content if choice and choice.finish_reason == "stop" else ""
        return Reply(text if isinstance(text, str) else "", counts)

    def action(self, text, screenshot):
        return native_action(text, screenshot)
