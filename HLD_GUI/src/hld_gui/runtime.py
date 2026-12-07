"""Bounded orchestration of host roles using a pinned collaboration bundle."""
from dataclasses import dataclass
import json
from time import monotonic

from .contracts import Artifact, Host, Observation, RoleReply, RoleRequest, Usage
from .schema import Bundle, CHANNELS, PHASES, SIGNALS, Step, canonical, matches


class HarnessError(RuntimeError):
    def __init__(self, kind, message):
        self.kind = kind
        super().__init__(message)


@dataclass(frozen=True)
class Limits:
    max_calls: int = 150
    seconds: float = 7200

    def __post_init__(self):
        if type(self.max_calls) is not int or self.max_calls < 1:
            raise ValueError("max_calls must be positive")
        if type(self.seconds) not in (int, float) or not 0 < self.seconds < float("inf"):
            raise ValueError("seconds must be finite and positive")


@dataclass(frozen=True)
class Segment:
    paradigm: str
    phase: str
    roles: tuple[str, ...]
    accepted: bool | None


def _json(value):
    """Detach caller-owned JSON; observations carry references, never live handles."""
    if isinstance(value, dict) and any(not isinstance(k, str) for k in value):
        raise ValueError("JSON keys must be strings")
    if isinstance(value, dict):
        return {k: _json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json(v) for v in value]
    if value is None or type(value) in (str, bool, int, float):
        return json.loads(canonical(value))
    raise ValueError("Expected JSON values; use host-owned references for media")


def _signals(value):
    if not isinstance(value, dict) or any(k not in SIGNALS or type(v) is not bool for k, v in value.items()):
        raise ValueError("Unknown or non-boolean semantic signal")
    return dict(value)


def _baseline(phase):
    if phase == "start":
        return (Step("converter"), Step("planner", inputs=("contract",), fresh=("contract",)),
                Step("solver", inputs=("contract", "plan"), fresh=("plan",)))
    if phase == "review":
        return (Step("critic"),)
    return (Step("monitor", inputs=("contract", "plan", "action")),
            Step("planner", when={"replan_requested": True}, inputs=("contract", "plan", "assessment"), fresh=("assessment",)),
            Step("solver", inputs=("contract", "plan", "assessment"), fresh=("assessment",)))


class Episode:
    """One task, one immutable bundle. No model transport, GUI parser or evaluator.

    Host callbacks implement existing roles. Each artifact retains its observation
    revision, including explicitly reused older plans. Errors close the episode;
    fallback is selected before calls and never replays partially executed work.
    """

    def __init__(self, host: Host, bundle: Bundle | None = None, *, limits=Limits(), sink=None):
        self.host = host
        self._bundle = Bundle.from_dict((bundle or Bundle()).to_dict())
        self.limits = limits
        self.sink = sink
        self.deadline = monotonic()+limits.seconds
        self.calls = 0
        self.usage = Usage(0, 0)
        self.unknown_calls = 0
        self.events = []
        self.started = self.closed = False
        self._observation = None
        self._artifacts = {}
        self._signals = {}
        self._review_revision = None

    @property
    def bundle(self):
        return self._bundle

    def _emit(self, event, **values):
        record = dict(event=event, bundle_id=self.bundle.identity, **values)
        self.events.append(_json(record))
        if self.sink:
            try:
                self.sink(_json(record))
            except Exception as exc:
                self.closed = True
                raise HarnessError("trace_error", "Trace sink failed; episode cannot resume") from exc

    def _fail(self, kind, message):
        self.closed = True
        self._emit("error", kind=kind, message=message, calls=self.calls, unknown_calls=self.unknown_calls)
        raise HarnessError(kind, message)

    def _observe(self, *, after_action=False):
        try:
            value = self.host.observe()
            if not isinstance(value, Observation) or not isinstance(value.task_id, str) or not value.task_id or not isinstance(value.task, str) or not value.task:
                raise ValueError("Host must return a nonempty task identity and text")
            if type(value.revision) is not int or value.revision < 0 or not isinstance(value.data, dict):
                raise ValueError("Invalid observation revision or data")
            current = Observation(value.task_id, value.task, value.revision, _signals(dict(value.signals)), _json(value.data))
        except Exception as exc:
            self._fail("observation_error", str(exc))
        old = self._observation
        if old:
            if (current.task_id, current.task) != (old.task_id, old.task):
                self._fail("task_changed", "Task identity and original task are immutable within an episode")
            if current.revision < old.revision or (after_action and current.revision <= old.revision):
                self._fail("stale_observation", "Solver must produce a newer acknowledged observation revision")
            if current.revision == old.revision and current.data != old.data:
                self._fail("stale_observation", "Changed observation data requires a new revision")
        self._observation = current
        # Signals from the host describe this observation, not previous tasks.
        self._signals = dict(current.signals)
        self._emit("observation", task_id=current.task_id, revision=current.revision,
                   signals=self._signals, data=current.data)

    def _missing(self, step):
        return [key for key in step.fresh if key not in self._artifacts or self._artifacts[key].revision != self._observation.revision]

    def _select(self, phase):
        candidates = sorted((p for p in self.bundle.paradigms if p.phase == phase and matches(p.when, self._signals)),
                            key=lambda p: (-p.priority, -len(p.when), p.name))
        for candidate in candidates:
            first = next(s for s in candidate.steps if matches(s.when, self._signals))
            missing = self._missing(first)
            if not missing:
                return candidate.name, candidate.steps
            self._emit("ineligible", paradigm=candidate.name, missing=missing)
        return "baseline:"+phase, _baseline(phase)

    def _invoke(self, name, index, step):
        if self.calls >= self.limits.max_calls or monotonic() >= self.deadline:
            self._fail("budget", "Episode call or time limit reached")
        missing = self._missing(step)
        if missing:
            self._fail("missing_input", "Fresh input required: " + ", ".join(missing))
        artifacts = {key: Artifact(a.role, a.revision, _json(a.value)) for key in step.inputs
                     if (a := self._artifacts.get(key)) is not None}
        obs = self._observation
        request = RoleRequest(step.role, Observation(obs.task_id, obs.task, obs.revision, dict(self._signals), _json(obs.data)),
                              artifacts, self.bundle.identity, name, index, self.deadline)
        self._emit("invoke", role=step.role, paradigm=name, step=index, revision=obs.revision,
                   artifacts={k:dict(role=a.role, revision=a.revision) for k,a in artifacts.items()})
        self.calls += 1
        try:
            reply = self.host.invoke(request)
        except Exception as exc:
            self.unknown_calls += 1
            self.usage = Usage(None, None)
            self._fail("host_error", type(exc).__name__+": "+str(exc))
        if not isinstance(reply, RoleReply) or not isinstance(reply.usage, Usage):
            self.unknown_calls += 1
            self.usage = Usage(None, None)
            self._fail("protocol", "Expected RoleReply with explicit Usage")
        usage = reply.usage
        self.usage = Usage(None if self.usage.input_tokens is None or usage.input_tokens is None else self.usage.input_tokens+usage.input_tokens,
                           None if self.usage.output_tokens is None or usage.output_tokens is None else self.usage.output_tokens+usage.output_tokens)
        if not usage.known:
            self.unknown_calls += 1
        self._emit("usage", role=step.role, input_tokens=usage.input_tokens, output_tokens=usage.output_tokens)
        if not usage.known:
            self._fail("unknown_usage", "Usage unknown; no automatic replay")
        try:
            if type(reply.revision) is not int or reply.revision != obs.revision or not isinstance(reply.value, dict):
                raise ValueError("Role output must refer to its input observation revision")
            value = _json(reply.value)
            updates = _signals(dict(reply.signals))
            if step.role != "monitor" and updates:
                raise ValueError("Only Monitor may update collaboration signals")
            if "completion_claimed" in updates:
                raise ValueError("Completion claims belong to the host")
            if step.role == "critic":
                if type(reply.accepted) is not bool:
                    raise ValueError("Critic must return an explicit boolean verdict")
            elif reply.accepted is not None:
                raise ValueError("Only Critic may accept completion")
        except (ValueError, TypeError) as exc:
            self._fail("protocol", str(exc))
        if monotonic() >= self.deadline:
            self._fail("budget", "Role exceeded the episode deadline")
        self._artifacts[CHANNELS[step.role]] = Artifact(step.role, obs.revision, value)
        self._signals.update(updates)
        self._emit("handoff", role=step.role, channel=CHANNELS[step.role], revision=obs.revision,
                   signals=updates, value=value, accepted=reply.accepted)
        if step.role == "solver":
            self._observe(after_action=True)
        return reply.accepted

    def dispatch(self, phase="step"):
        if self.closed:
            raise HarnessError("closed", "Episode is closed; create a new episode for a new task")
        if phase not in PHASES:
            raise ValueError("Unknown phase")
        if (phase == "start") == self.started:
            raise HarnessError("phase", "Call start exactly once before step or review")
        self._observe()
        if phase == "step" and self._signals.get("completion_claimed") is True:
            phase = "review"
        if phase == "review":
            if self._review_revision == self._observation.revision:
                self._fail("repeated_review", "A rejected review needs a new observation before another review")
            self._review_revision = self._observation.revision
        name, steps = self._select(phase)
        self._emit("selection", paradigm=name, phase=phase, signals=self._signals,
                   fallback=name.startswith("baseline:"))
        roles, accepted = [], None
        for index, step in enumerate(steps):
            if matches(step.when, self._signals):
                verdict = self._invoke(name, index, step)
                roles.append(step.role)
                if verdict is not None:
                    accepted = verdict
            else:
                self._emit("skip", paradigm=name, step=index, role=step.role)
        self.started = True
        self.closed = accepted is True
        self._emit("segment_end", paradigm=name, phase=phase, roles=roles, accepted=accepted)
        return Segment(name, phase, tuple(roles), accepted)
