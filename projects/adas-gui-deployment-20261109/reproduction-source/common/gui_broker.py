"""A plainly labeled synthetic GUI; never a real desktop or benchmark."""
import base64
import copy
import io
import math

from PIL import Image, ImageDraw


class SimulatedGUI:
    def __init__(self, task: dict):
        self._task = copy.deepcopy(task)
        self._width, self._height = 640, 360
        self._history = []
        self._text = ""
        self._clicks = []
        self._cursor = [0, 0]
        self._scroll = [0, 0]
        self._selected = False
        self._done = False
        self._answer = None
        self._feedback = "Synthetic fixture ready"
        self._revision = 0

    def _active(self):
        if self._done:
            raise RuntimeError("episode already finished")

    def _coordinate(self, x, y):
        if any(isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n) for n in (x, y)):
            raise ValueError("coordinates must be finite numbers")
        if not (0 <= x < self._width and 0 <= y < self._height):
            raise ValueError("coordinates outside synthetic viewport")
        return [int(x), int(y)]

    def _observation(self):
        image = Image.new("RGB", (self._width, self._height), "#e8eef5")
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, 639, 41), fill="#183454")
        draw.text((14, 14), "SYNTHETIC OFFLINE GUI - NOT A BENCHMARK", fill="white")
        draw.text((16, 57), "Instruction: " + str(self._task.get("instruction", ""))[:85], fill="#183454")
        draw.rounded_rectangle((16, 98, 623, 206), radius=8, fill="white", outline="#7186a0", width=2)
        draw.text((28, 113), "Editable fixture field", fill="#526881")
        draw.text((28, 151), self._text[-85:], fill="#152a42")
        draw.text((16, 228), "Scroll: " + str(self._scroll), fill="#183454")
        draw.text((16, 252), self._feedback[:90], fill="#183454")
        draw.text((16, 280), "State revision: " + str(self._revision), fill="#183454")
        draw.text((16, 310), "Finished" if self._done else "Episode active", fill="#183454")
        x, y = self._cursor
        draw.line((x-5, y, x+5, y), fill="#df4238", width=2)
        draw.line((x, y-5, x, y+5), fill="#df4238", width=2)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return {"screenshot": "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii"),
                "width": self._width, "height": self._height,
                "history": copy.deepcopy(self._history), "feedback": self._feedback, "synthetic": True}

    def observe(self):
        self._active()
        return self._observation()

    def act(self, action):
        self._active()
        if not isinstance(action, dict):
            raise ValueError("action must be an object")
        action = copy.deepcopy(action)
        kind = action.get("type")
        if kind == "finish":
            return self.finish(action.get("answer"))
        if kind in ("click", "double_click"):
            point = self._coordinate(action.get("x"), action.get("y"))
            self._cursor = point
            self._clicks.append(point)
        elif kind == "drag":
            start = action.get("start", [action.get("from_x", action.get("x")), action.get("from_y", action.get("y"))])
            end = action.get("end", [action.get("to_x"), action.get("to_y")])
            if not isinstance(start, (list, tuple)) or not isinstance(end, (list, tuple)) or len(start) != 2 or len(end) != 2:
                raise ValueError("drag requires start/end coordinate pairs")
            self._coordinate(*start)
            self._cursor = self._coordinate(*end)
        elif kind == "scroll":
            dx, dy = action.get("dx", 0), action.get("dy", 0)
            if any(isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n) for n in (dx, dy)):
                raise ValueError("scroll deltas must be finite numbers")
            self._scroll = [self._scroll[0] + dx, self._scroll[1] + dy]
        elif kind == "type":
            text = action.get("text")
            if not isinstance(text, str):
                raise ValueError("type requires text")
            if len(self._text) + len(text) > 100_000:
                raise ValueError("synthetic field length exceeded")
            self._text = text if self._selected else self._text + text
            self._selected = False
        elif kind == "hotkey":
            keys = action.get("keys")
            if isinstance(keys, str):
                keys = keys.split("+")
            if not isinstance(keys, list) or not keys or not all(isinstance(key, str) and key for key in keys):
                raise ValueError("hotkey requires keys")
            normalized = [key.lower() for key in keys]
            if normalized in (["ctrl", "a"], ["control", "a"], ["cmd", "a"]):
                self._selected = True
            elif normalized in (["backspace"], ["delete"]):
                self._text = "" if self._selected else self._text[:-1]
                self._selected = False
        elif kind == "wait":
            seconds = action.get("seconds", 0)
            if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or not 0 <= seconds <= 60:
                raise ValueError("wait seconds must be between zero and sixty")
            # Advance synthetic state without blocking the host.
        else:
            raise ValueError("unsupported synthetic action: " + str(kind))
        self._history.append(action)
        self._revision += 1
        self._feedback = "Applied synthetic " + kind
        return self._observation()

    def finish(self, answer=None):
        self._active()
        self._done = True
        self._answer = copy.deepcopy(answer)
        self._history.append({"type": "finish", "answer": copy.deepcopy(answer)})
        self._feedback = "Synthetic episode finished"
        self._revision += 1
        return self._observation()

    def score(self):
        """Evaluator-only API. The RPC worker never receives this object."""
        if not self._done:
            return 0.0
        goal = self._task.get("goal", {})
        if not goal:
            if "target_text" in self._task:
                goal = {"text": self._task["target_text"]}
            elif "target" in self._task:
                goal = {"clicked": self._task["target"]}
            else:
                return 0.0
        matches = []
        for key, value in goal.items():
            if key == "text":
                matches.append(self._text == value)
            elif key == "clicked":
                matches.append(list(value) in self._clicks)
            elif key == "answer":
                matches.append(self._answer == value)
            else:
                matches.append(False)
        return float(bool(matches) and all(matches))
