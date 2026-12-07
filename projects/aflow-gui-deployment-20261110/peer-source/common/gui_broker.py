"""Capabilities visible to one candidate. No evaluator or environment object crosses IPC."""
import base64
import math
import time
from .budget import BudgetStop
from .model_client import parse_json_response

ACTION_FIELDS = {
    "click": {"x", "y"}, "double_click": {"x", "y"},
    "drag": {"x", "y", "to_x", "to_y"}, "scroll": {"dx", "dy"},
    "type": {"text"}, "hotkey": {"keys"}, "wait": {"seconds"}, "finish": {"answer"},
}
PROTOCOL = {"version": 1, "coordinates": "integer CSS pixels; viewport 800x600", "actions": {k: sorted(v) for k,v in ACTION_FIELDS.items()}}


class InvalidAction(ValueError):
    pass


class EnvironmentFault(RuntimeError):
    pass


def validate_action(action, width=800, height=600):
    if not isinstance(action, dict) or action.get("type") not in ACTION_FIELDS:
        raise InvalidAction("Unknown GUI action")
    kind = action["type"]
    fields = set(action) - {"type"}
    if fields != ACTION_FIELDS[kind]:
        raise InvalidAction("Unexpected or missing action fields")
    for name, edge in (("x", width), ("y", height), ("to_x", width), ("to_y", height)):
        if name in action and (type(action[name]) is not int or not 0 <= action[name] < edge):
            raise InvalidAction("Coordinate outside viewport")
    if kind == "type" and (not isinstance(action["text"], str) or len(action["text"]) > 10000):
        raise InvalidAction("Invalid typing payload")
    if kind == "hotkey" and (not isinstance(action["keys"], list) or not 1 <= len(action["keys"]) <= 4
            or any(not isinstance(key, str) or not key.isalnum() for key in action["keys"])):
        raise InvalidAction("Invalid hotkey")
    if kind == "wait" and (type(action["seconds"]) not in (int, float) or not math.isfinite(action["seconds"]) or not 0 <= action["seconds"] <= 2):
        raise InvalidAction("Invalid wait duration")
    if kind == "scroll" and any(type(action[key]) is not int or abs(action[key]) > 4000 for key in ("dx", "dy")):
        raise InvalidAction("Invalid scroll amount")
    if kind == "finish" and action["answer"] is not None and not isinstance(action["answer"], str):
        raise InvalidAction("Invalid finish answer")
    return action


class GuiBroker:
    def __init__(self, environment, model, budget, journal, limits, phase):
        self._environment, self._model, self._budget, self._journal = environment, model, budget, journal
        self._limits, self._phase = limits, phase
        self._deadline = min(budget.deadline, time.monotonic() + limits["seconds"])
        self._history = []
        self._steps = self._calls = self._observations = 0
        self._last_observation = 0.0
        self.finished = False
        self._issued_images = set()

    def remaining(self):
        return max(0, self._deadline - time.monotonic())

    def _check(self):
        self._budget.check()
        if self.finished:
            raise BudgetStop("Episode has already finished")
        if time.monotonic() >= self._deadline:
            raise BudgetStop("Episode wall-time exhausted")

    def _observe(self):
        self._check()
        if self._observations >= self._limits["observations"]:
            raise BudgetStop("Screenshot request limit reached")
        interval = self._limits.get("observation_interval", 0.02)
        delay = max(0, interval - (time.monotonic()-self._last_observation))
        if delay > self.remaining():
            raise BudgetStop("Screenshot rate limit exceeds remaining time")
        time.sleep(delay)
        self._check()
        self._observations += 1
        try:
            png = self._environment.screenshot()
        except Exception as exc:
            raise EnvironmentFault("Screenshot outcome unknown; no retry") from exc
        self._last_observation = time.monotonic()
        image = "data:image/png;base64," + base64.b64encode(png).decode()
        self._issued_images.add(image)
        return dict(screenshot=image,
            width=800, height=600, history=self._history[-self._limits.get("history", 12):])

    def dispatch(self, method, args):
        self._check()
        if method == "observe":
            return self._observe()
        if method == "llm":
            if self._calls >= self._limits["calls"]:
                raise BudgetStop("Episode model-call limit reached")
            self._calls += 1  # Even malformed responses consume the allowance.
            role = args.get("role", "Custom")
            messages = args["messages"]
            if not isinstance(role, str) or not isinstance(messages, list) or not messages:
                raise ValueError("Invalid model request")
            images = args.get("images", [])
            if not isinstance(images, list) or len(images) > 4 or any(not isinstance(x, str) or not x.startswith("data:image/png;base64,") for x in images):
                raise ValueError("Invalid model images")
            if any(image not in self._issued_images for image in images):
                raise ValueError("Images must be observations issued to this episode")
            return parse_json_response(self._model.call(role, messages, images, args.get("response_schema"),
                phase=self._phase, timeout=self.remaining()))
        if method == "act":
            if self._steps >= self._limits["actions"]:
                raise BudgetStop("GUI action limit reached")
            action = args.get("action")
            try:
                validate_action(action)
            except InvalidAction as exc:
                self._journal.emit("action_rejected", action=action, reason=str(exc))
                raise
            if action["type"] == "finish":
                return self.dispatch("finish", {"answer": action["answer"]})
            self._steps += 1
            try:
                self._environment.act(action)
            except Exception as exc:
                raise EnvironmentFault("GUI action outcome unknown; no retry") from exc
            feedback = dict(action=action, status="executed", index=self._steps)
            self._history.append(feedback)
            self._journal.emit("action", **feedback)
            # Never repeat an unknown GUI operation; environment exceptions terminate evaluation.
            return dict(feedback=feedback, observation=self._observe())
        if method == "finish":
            self.finished = True
            self._journal.emit("finish", answer=args.get("answer"), steps=self._steps, calls=self._calls)
            return {"finished": True}
        raise PermissionError("No such candidate capability")
