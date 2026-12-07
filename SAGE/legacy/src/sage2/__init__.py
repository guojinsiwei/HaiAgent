"""SAGE 2.0 with native screenshot coordinates and a common comparison budget."""
from dataclasses import asdict
from collections import deque
from hashlib import sha256
import json
from pathlib import Path
from time import monotonic
from uuid import uuid4
from io import BytesIO

from PIL import Image, ImageChops, ImageStat

from sage import agent
from sage.learning import Policy

from .client import OpenCUAClient
from .profile import PROFILE, Profile

__all__ = ["run", "OpenCUAClient", "PROFILE", "Profile"]


class _GuardedModel:
    def __init__(self, model, episode):
        self.model, self.episode = model, episode

    def __getattr__(self, name):
        return getattr(self.model, name)

    def action(self, raw, image):
        action = self.model.action(raw, image)
        self.episode.check_repetition(action, image)
        return action


class _Episode(agent._Episode):
    def __init__(self, goal, env, model, policy, profile, trace):
        super().__init__(goal, env, model, policy, profile.limits(), trace)
        self.deadline = monotonic() + profile.max_seconds
        self.model = _GuardedModel(model, self)
        self.action_views = deque(maxlen=12)
        self.loop_replanned = False

    def observe(self):
        self.current_png = super().observe()
        return self.current_png

    def log(self, event, **data):
        if event == "dispatch":
            self.action_views.append((data["action"], self.current_png))
            self.loop_replanned = False
        super().log(event, **data)

    def check_repetition(self, action, image):
        if action.kind in {"done", "fail", "wait"}:
            return
        def view(png):
            with Image.open(BytesIO(png)) as frame:
                return frame.convert("RGB").resize((320, 180))
        current = view(image)
        repeated = 0
        for previous, png in self.action_views:
            if previous["kind"] != action.kind or previous["args"].keys() != action.args.keys():
                continue
            same = all(abs(value - action.args[key]) <= 8 if key in {"x", "y", "to_x", "to_y"}
                       else value == action.args[key] for key, value in previous["args"].items())
            if same and max(ImageStat.Stat(ImageChops.difference(current, view(png))).mean) <= 0.5:
                repeated += 1
        if repeated < 3:
            return
        label = agent._action_label(action)
        self.log("repeat_blocked", action=asdict(action), frame=self.frame_id, matches=repeated)
        self.unfinished = (f"Repeated action blocked on a recurring screen: {label}. "
                           "Choose a different control or route and identify visible task progress.")
        if not self.loop_replanned:
            self.loop_replanned = True
            self.replan(image, self.unfinished)
        raise ValueError("repeated action on a recurring screen; follow the alternative route")

    def tick_policy(self, image):
        # Every outer decision returns either one GUI action or completion. The
        # common runner stops after dispatching the final allowed GUI action.
        if self.result.actions >= self.limits.max_actions:
            raise agent._End("action_limit", "outer decision limit reached")
        return super().tick_policy(image)

    def call(self, role, image, prompt, *, prior=None):
        if monotonic() >= self.deadline:
            raise agent._End("timeout", "episode deadline reached")
        return super().call(role, image, prompt, prior=prior)


def run(goal, env, model, *, profile=PROFILE, trace=None, task_id=None, split="test",
        case_version=None, policy=None):
    """Solve one episode using a pinned profile and the original SAGE controller."""
    if not isinstance(goal, str) or not goal.strip() or len(goal) > 8192:
        raise ValueError("goal must contain 1–8192 characters")
    if split not in {"train", "validation", "test"}:
        raise ValueError("invalid task split")
    if getattr(model, "profile", profile) != profile:
        raise ValueError("controller and model client must use the same profile")
    episode = _Episode(goal, env, model, policy or Policy(), profile, trace)
    snapshot = asdict(profile)
    comparison = None
    if case_version:
        sources = sha256()
        for file in sorted(Path(__file__).parent.glob("*.py")):
            sources.update(file.read_bytes())
        identity = json.dumps([case_version, "SAGE 2.0", snapshot, sources.hexdigest()], sort_keys=True)
        comparison = agent._comparison_key(goal, model, env, episode.limits, identity)
    metadata = dict(run_id=trace.run_id if trace else uuid4().hex, task_id=task_id, split=split,
                    method="SAGE 2.0", profile=snapshot, policy=episode.policy.to_dict(),
                    comparison_key=comparison, limits=asdict(episode.limits), model=profile.model)
    episode.log("start", goal=goal, **metadata)
    try:
        episode.execute()
    except agent._End as end:
        episode.result.status, episode.result.detail = end.status, end.detail
    except Exception as exc:
        episode.result.status = "execution_error"
        episode.result.detail = f"{type(exc).__name__}: {str(exc)[:240]}"
    result = episode.result
    episode.log("end", status=result.status, detail=result.detail)
    if trace is not None:
        trace.finish({**metadata, **asdict(result), "tokens": result.tokens, "score": None})
    return result
