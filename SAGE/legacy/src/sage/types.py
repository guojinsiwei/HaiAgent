"""Data exchanged between the controller, the model and the GUI backend."""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Usage:
    input_tokens: int | None
    output_tokens: int | None

    def __post_init__(self):
        for count in (self.input_tokens, self.output_tokens):
            if count is not None and (type(count) is not int or count < 0):
                raise ValueError("token counts must be nonnegative integers or None")


@dataclass(frozen=True)
class Reply:
    text: str
    usage: Usage


@dataclass(frozen=True)
class Action:
    kind: str
    args: dict

    def __post_init__(self):
        fields = {
            "click": {"x", "y"}, "double_click": {"x", "y"}, "right_click": {"x", "y"},
            "move": {"x", "y"}, "drag": {"x", "y", "to_x", "to_y"},
            "scroll": {"dx", "dy"}, "hotkey": {"keys"}, "press": {"key"},
            "type": {"text"}, "wait": {"seconds"}, "done": {"answer"}, "fail": {"reason"},
        }
        if self.kind not in fields or not isinstance(self.args, dict):
            raise ValueError("unknown action or invalid arguments")
        required = fields[self.kind]
        if self.kind == "scroll" and ("x" in self.args or "y" in self.args):
            required = required | {"x", "y"}
        if self.args.keys() != required:
            raise ValueError(f"invalid arguments for {self.kind}")
        for key, val in self.args.items():
            if key in ("x", "y", "to_x", "to_y") and (type(val) is not int or val < 0):
                raise ValueError(f"{key} must be a nonnegative pixel coordinate")
            if key in ("dx", "dy") and type(val) is not int:
                raise ValueError("wheel deltas must be integer pixels")
            if key in ("text", "key", "answer", "reason") and not isinstance(val, str):
                raise ValueError(f"{key} must be text")
            if key == "key" and not val.strip():
                raise ValueError("key must be nonempty")
            if key == "seconds" and (type(val) not in (float, int) or not math.isfinite(val) or not 0 <= val <= 10):
                raise ValueError("wait must be between 0 and 10 seconds")
            if key == "keys" and (not isinstance(val, list) or not 1 <= len(val) <= 6
                                  or not all(isinstance(k, str) and k.strip() for k in val)):
                raise ValueError("hotkey requires between one and six named keys")
