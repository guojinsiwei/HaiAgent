"""One GUI episode. Policy is fixed for its duration."""
from collections import deque
from dataclasses import asdict, dataclass, field
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from PIL import Image, ImageChops, ImageStat

from .learning import Policy
from .types import Action, Reply


class Environment(Protocol):
    def observe(self) -> bytes: ...
    def execute(self, action: Action) -> None: ...


class Model(Protocol):
    def predict(self, goal: str, screenshot: bytes, context: str, *, max_tokens: int) -> Reply: ...
    def review(self, prompt: str, screenshot: bytes, *, max_tokens: int) -> Reply: ...
    def review_evidence(self, prompt: str, current: bytes, prior: bytes, *, max_tokens: int) -> Reply: ...
    def action(self, text: str, screenshot: bytes) -> Action: ...


@dataclass(frozen=True)
class Limits:
    max_actions: int = 30
    max_calls: int = 45
    solver_tokens: int = 256
    review_tokens: int = 160
    stop_at_tokens: int | None = None

    def __post_init__(self):
        for value in asdict(self).values():
            if value is not None and (type(value) is not int or value < 1):
                raise ValueError("limits must be positive integers")
        if None in (self.max_actions, self.max_calls, self.solver_tokens, self.review_tokens):
            raise ValueError("action, call and generation limits are required")


class Trace:
    """A fresh directory per episode. Pending requests and actions survive an interruption."""
    def __init__(self, directory: Path, *, save_frames: bool = True):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=False)
        self.run_id = uuid4().hex
        self.save_frames = save_frames

    def event(self, kind, **data):
        with (self.directory / "events.jsonl").open("a", encoding="utf-8") as log:
            print(json.dumps({"event": kind, **data}, ensure_ascii=False), file=log)

    def frame(self, png: bytes) -> str:
        digest = sha256(png).hexdigest()
        if self.save_frames:
            file = self.directory / f"{digest}.png"
            if not file.exists():
                file.write_bytes(png)
        return digest

    def finish(self, data):
        tmp = self.directory / "result.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.directory / "result.json")


def _thumbnail(png):
    with Image.open(BytesIO(png)) as image:
        return image.convert("RGB").resize((64, 48), Image.Resampling.BOX)


def _similar(first, second):
    diff = ImageChops.difference(first, second)
    return max(ImageStat.Stat(diff).mean) <= 1.0


def _short(text, size):
    return text if len(text) <= size else text[:size - 1] + "…"


def _action_label(action):
    return _short(json.dumps(asdict(action), ensure_ascii=False, separators=(",", ":")), 160)


def _verdict_json(raw):
    lines = raw.strip().splitlines()
    if len(lines) >= 3 and lines[0].strip() in {"```", "```json"} and lines[-1].strip() == "```":
        raw = "\n".join(lines[1:-1])
    return json.loads(raw)


class _End(Exception):
    def __init__(self, status, detail):
        self.status, self.detail = status, detail


@dataclass
class Result:
    status: str = "running"
    detail: str = ""
    answer: str | None = None
    actions: int = 0
    calls: int = 0
    known_input_tokens: int = 0
    known_output_tokens: int = 0
    incomplete_usage_calls: int = 0
    decisions: list = field(default_factory=list)

    @property
    def tokens(self):
        if self.incomplete_usage_calls:
            return None
        return self.known_input_tokens + self.known_output_tokens


class _Episode:
    def __init__(self, goal, env, model, policy, limits, trace):
        self.goal, self.env, self.model = goal, env, model
        self.policy, self.limits, self.trace = policy, limits, trace
        self.result = Result()
        self.recent = deque(maxlen=4)
        self.tried_routes = deque(maxlen=2)
        self.views = deque(maxlen=4)
        self.evidence = deque(maxlen=6)
        self.route = ""
        self.note = ""
        self.unfinished = ""
        self.used_verdict_retry = False
        self.stalls = 0
        self.feedback = "none"
        self.frame_id = ""

    def log(self, event, **data):
        if self.trace is not None:
            self.trace.event(event, **data)

    def observe(self):
        png = self.env.observe()
        self.frame_id = self.trace.frame(png) if self.trace else sha256(png).hexdigest()
        self.log("observation", frame=self.frame_id)
        return png

    def context(self):
        context = {"route": self.route, "recent": list(self.recent), "feedback": self.note}
        if self.unfinished:
            context["unfinished"] = self.unfinished
        return json.dumps(context, ensure_ascii=False, separators=(",", ":"))

    def call(self, role, image, prompt, *, prior=None):
        r, limits = self.result, self.limits
        if r.calls >= limits.max_calls:
            raise _End("call_limit", "model call limit reached")
        cap = limits.solver_tokens if role == "solver" else limits.review_tokens
        if limits.stop_at_tokens is not None:
            if r.tokens is None:
                raise _End("usage_unknown", "cannot admit another request without complete usage")
            remaining = limits.stop_at_tokens - r.tokens
            if remaining < 1:
                raise _End("token_limit", "observed token threshold reached")
            cap = min(cap, remaining)
        r.calls += 1
        self.log("request", number=r.calls, role=role, frame=self.frame_id, max_tokens=cap)
        try:
            if role == "solver":
                reply = self.model.predict(self.goal, image, prompt, max_tokens=cap)
            elif prior is not None:
                reply = self.model.review_evidence(prompt, image, prior, max_tokens=cap)
            else:
                reply = self.model.review(prompt, image, max_tokens=cap)
        except Exception as exc:
            r.incomplete_usage_calls += 1
            # Provider exceptions can include the full image, headers or the request body.
            raise _End("model_error", f"{role} request failed ({type(exc).__name__})") from exc
        usage = reply.usage
        r.known_input_tokens += usage.input_tokens or 0
        r.known_output_tokens += usage.output_tokens or 0
        if usage.input_tokens is None or usage.output_tokens is None:
            r.incomplete_usage_calls += 1
        self.log("reply", number=r.calls, role=role, usage=asdict(usage), text=reply.text)
        return reply.text

    def tick_policy(self, image):
        plan = self.policy.should_plan(self.stalls, self.feedback)
        decision = {"stalled_steps": self.stalls, "feedback": self.feedback,
                    "action": "plan" if plan else "continue"}
        if plan:
            self.replan(image, "Little visible progress or a return to a recent screen.")
        return decision

    def replan(self, image, obstacle):
        prompt = ("Propose one different GUI route, its precondition, and one visible sign of "
                  f"progress. Keep it under 55 words.\nTask: {self.goal}\nObstacle: {obstacle}\n"
                  f"Current route and observations: {self.context()}\n"
                  f"Earlier routes followed by a stall: {list(self.tried_routes)}")
        route = self.call("planner", image, prompt).strip()
        if not route:
            raise _End("protocol_error", "planner returned no route")
        if self.route:
            self.tried_routes.append(_short(self.route, 150))
        self.route, self.stalls = _short(route, 380), 0

    def check_done(self, answer, image):
        archive = {name: (png, label) for name, png, label in self.evidence}
        menu = {name: label for name, (_, label) in archive.items()}
        prompt = ("Check every requested outcome against the screen. Opening a file proves only that it "
                  "opened. For requested edits or saves, look for the changed content and saved result. "
                  "Treat the proposed answer and action history as claims. Return one short JSON object. "
                  'If every outcome is supported: {"accept":true,"evidence":"visible facts"}. '
                  'If any outcome is missing: {"accept":false,"evidence":"missing outcome and next GUI step"}.\n'
                  f"Task: {self.goal}\nProposed answer: {answer}\nRecent observations: {self.context()}")
        if archive:
            prompt += ('\nTo inspect one earlier frame, return {"inspect":"frame ID"}. Frames: '
                       + json.dumps(menu, ensure_ascii=False))
        def request_verdict(instruction, prior=None):
            raw = self.call("verifier", image, instruction, prior=prior)
            try:
                return _verdict_json(raw)
            except json.JSONDecodeError:
                if self.used_verdict_retry:
                    raise
                self.used_verdict_retry = True
                self.log("verdict_retry", frame=self.frame_id)
                retry = (f"Task: {self.goal}\nClaim: {answer}\n"
                         'Check all requested results against the attached evidence. Reply only '
                         '{"accept":true|false,"evidence":"brief visible proof or missing next step"}.')
                return _verdict_json(self.call("verifier", image, retry, prior=prior))

        try:
            verdict = request_verdict(prompt)
            if isinstance(verdict, dict) and set(verdict) == {"inspect"}:
                choice = verdict["inspect"]
                if not isinstance(choice, str) or choice not in archive:
                    raise ValueError
                self.log("evidence_requested", selected=choice)
                followup = (prompt + f"\nYou requested {choice}. The earlier and current frames are "
                            "attached. Give a final accept/evidence JSON verdict now.")
                verdict = request_verdict(followup, prior=archive[choice][0])
            if (type(verdict) is not dict or set(verdict) != {"accept", "evidence"}
                    or type(verdict["accept"]) is not bool):
                raise ValueError
            reason = verdict["evidence"]
            if not isinstance(reason, str) or not reason.strip():
                raise ValueError
        except (ValueError, KeyError):
            self.log("invalid_verdict", frame=self.frame_id)
            self.unfinished = ("Completion is unconfirmed. Compare the visible result with the entire task. "
                               "Use a GUI action to complete a missing requirement or inspect its result.")
            return
        if verdict["accept"]:
            self.result.answer = answer
            raise _End("verified", _short(reason.strip(), 440))
        self.unfinished = "Complete or check this requirement via the GUI: " + _short(reason.strip(), 240)
        self.log("completion_rejected", reason=_short(reason.strip(), 240), frame=self.frame_id)

    def execute(self):
        image = self.observe()
        view = _thumbnail(image)
        self.views.append(view)
        invalid = 0
        last_reviewed_step = None
        last_blocked_view = None
        new_step = True
        while True:
            decision = self.tick_policy(image) if new_step else None
            new_step = False
            raw = self.call("solver", image, self.context())
            if decision is not None:
                self.result.decisions.append(decision)
                self.log("decision", **decision)
            try:
                action = self.model.action(raw, image)
            except ValueError as exc:
                invalid += 1
                self.log("invalid_action", reason=_short(str(exc), 200))
                if invalid >= 2:
                    raise _End("protocol_error", "two consecutive invalid actions")
                self.note = f"Action rejected: {_short(str(exc), 120)}. Return one GUI action, then observe."
                continue
            invalid = 0
            if action.kind == "fail":
                if last_blocked_view == self.frame_id:
                    raise _End("unverified", "solver is still blocked after replanning")
                last_blocked_view = self.frame_id
                obstacle = _short(action.args["reason"], 220)
                self.replan(image, obstacle)
                self.note = obstacle
                continue
            if action.kind == "done":
                if self.result.actions == last_reviewed_step:
                    raise _End("unverified", "completion was resubmitted without a GUI check")
                # A fresh observation can capture a delayed change after the last GUI action.
                image = self.observe()
                view = _thumbnail(image)
                self.check_done(action.args["answer"], image)
                last_reviewed_step = self.result.actions
                continue
            if self.result.actions >= self.limits.max_actions:
                raise _End("action_limit", "GUI action limit reached")
            before = self.frame_id
            self.evidence.append((f"F{self.result.actions}", image, "before " + _action_label(action)))
            self.log("dispatch", action=asdict(action), frame=before)
            self.env.execute(action)
            self.result.actions += 1
            image = self.observe()
            next_view = _thumbnail(image)
            if _similar(view, next_view):
                feedback = "little visible change"
                self.feedback = "unchanged"
            elif any(_similar(old, next_view) for old in self.views):
                feedback = "returned to a recent view"
                self.feedback = "revisit"
            else:
                feedback = "new view"
                self.feedback = "changed"
            self.recent.append(f"{_action_label(action)} -> {feedback}")
            self.log("effect", before=before, after=self.frame_id, feedback=feedback)
            self.stalls = 0 if feedback == "new view" else self.stalls + 1
            self.views.append(next_view)
            view = next_view
            self.note = ""
            new_step = True


def _comparison_key(goal, model, env, limits, case_version):
    # Include runtime code and external fixture identity. The tested policy is the variable.
    code = sha256()
    for name in ("agent.py", "types.py", "learning.py", "environments.py", "benchmark.py", "opencua.py"):
        code.update(Path(__file__).with_name(name).read_text(encoding="utf-8").encode())
    identity = [goal, case_version, type(env).__name__, type(model).__name__,
                getattr(model, "model", None), getattr(model, "max_image_pixels", None),
                asdict(limits), code.hexdigest()]
    return sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def run(goal: str, env: Environment, model: Model, *, policy: Policy | None = None,
        limits: Limits | None = None, trace: Trace | None = None, task_id: str | None = None,
        split: str = "test", case_version: str | None = None) -> Result:
    if not isinstance(goal, str) or not goal.strip() or len(goal) > 8192:
        raise ValueError("goal must contain 1–8192 characters")
    if split not in {"train", "validation", "test"}:
        raise ValueError("invalid task split")
    episode = _Episode(goal, env, model, policy or Policy(), limits or Limits(), trace)
    comparison = _comparison_key(goal, model, env, episode.limits, case_version) if case_version else None
    identity = dict(run_id=trace.run_id if trace else uuid4().hex, task_id=task_id, split=split, policy=episode.policy.to_dict(),
                    comparison_key=comparison,
                    limits=asdict(episode.limits), model=getattr(model, "model", type(model).__name__))
    episode.log("start", goal=goal, **identity)
    try:
        episode.execute()
    except _End as end:
        episode.result.status, episode.result.detail = end.status, end.detail
    except Exception as exc:
        episode.result.status = "execution_error"
        episode.result.detail = f"{type(exc).__name__}: {_short(str(exc), 240)}"
    result = episode.result
    episode.log("end", status=result.status, detail=result.detail)
    if trace is not None:
        trace.finish({**identity, **asdict(result), "tokens": result.tokens, "score": None})
    return result
