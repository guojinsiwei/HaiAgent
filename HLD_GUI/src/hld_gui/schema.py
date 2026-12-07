"""Versioned collaboration data; no prompts, actions or executable code."""
from dataclasses import dataclass, field
from hashlib import sha256
import json
from types import MappingProxyType
from typing import Mapping

ROLES = ("converter", "planner", "solver", "monitor", "critic")
PHASES = ("start", "step", "review")
CHANNELS = dict(zip(ROLES, ("contract", "plan", "action", "assessment", "verdict")))
SIGNALS = frozenset({"route_blocked", "no_progress", "evidence_conflict", "experience_conflict",
                     "evidence_missing", "plan_stale", "replan_requested", "completion_claimed"})


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _keys(value, expected):
    if not isinstance(value, dict) or set(value) != set(expected):
        raise ValueError("Unexpected or missing fields: " + repr(expected))


def _condition(value):
    if not isinstance(value, Mapping) or any(k not in SIGNALS or type(v) is not bool for k, v in value.items()):
        raise ValueError("Conditions require known signals with boolean values")
    return MappingProxyType(dict(value))


def matches(condition, signals):
    # Absence means unknown; it never matches an explicit false condition.
    return all(key in signals and signals[key] is value for key, value in condition.items())


@dataclass(frozen=True)
class Step:
    role: str
    when: Mapping[str, bool] = field(default_factory=dict)
    inputs: tuple[str, ...] = ()
    fresh: tuple[str, ...] = ()

    def __post_init__(self):
        if self.role not in ROLES:
            raise ValueError("Unknown role")
        object.__setattr__(self, "when", _condition(self.when))
        for name in ("inputs", "fresh"):
            value = getattr(self, name)
            if not isinstance(value, (list, tuple)) or any(x not in CHANNELS.values() for x in value) or len(set(value)) != len(value):
                raise ValueError("Invalid artifact channels")
            object.__setattr__(self, name, tuple(value))
        if not set(self.fresh) <= set(self.inputs):
            raise ValueError("Fresh dependencies must be declared inputs")

    def to_dict(self):
        return dict(role=self.role, when=dict(self.when), inputs=list(self.inputs), fresh=list(self.fresh))

    @classmethod
    def from_dict(cls, value):
        _keys(value, ("role", "when", "inputs", "fresh"))
        return cls(**value)


@dataclass(frozen=True)
class Paradigm:
    name: str
    phase: str
    steps: tuple[Step, ...]
    when: Mapping[str, bool] = field(default_factory=dict)
    priority: int = 0

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name or len(self.name) > 80 or self.name.startswith("baseline:"):
            raise ValueError("Invalid paradigm name")
        if self.phase not in PHASES or type(self.priority) is not int or not -100 <= self.priority <= 100:
            raise ValueError("Invalid phase or priority")
        object.__setattr__(self, "when", _condition(self.when))
        if not isinstance(self.steps, (list, tuple)) or not 1 <= len(self.steps) <= 12 or any(not isinstance(s, Step) for s in self.steps):
            raise ValueError("A paradigm needs 1..12 typed steps")
        object.__setattr__(self, "steps", tuple(self.steps))
        roles = [s.role for s in self.steps]
        if self.phase == "review":
            if roles[-1] != "critic" or self.steps[-1].when or any(r in {"converter", "solver"} for r in roles) or roles.count("critic") != 1:
                raise ValueError("Review ends with unconditional independent Critic; no GUI execution")
        elif "critic" in roles:
            raise ValueError("Critic is reserved for review")
        if self.phase == "start":
            if roles[0] != "converter" or self.steps[0].when or roles.count("converter") != 1:
                raise ValueError("Start begins with unconditional Converter")
        elif "converter" in roles:
            raise ValueError("Converter is reserved for start")
        if self.phase != "review" and (roles[-1] != "solver" or self.steps[-1].when):
            raise ValueError("Execution phases end with unconditional Solver")

    def to_dict(self):
        return dict(name=self.name, phase=self.phase, when=dict(self.when), priority=self.priority,
                    steps=[s.to_dict() for s in self.steps])

    @classmethod
    def from_dict(cls, value):
        _keys(value, ("name", "phase", "when", "priority", "steps"))
        if not isinstance(value["steps"], list):
            raise ValueError("Steps must be a JSON array")
        return cls(**{**value, "steps": tuple(Step.from_dict(x) for x in value["steps"])})


@dataclass(frozen=True)
class Bundle:
    paradigms: tuple[Paradigm, ...] = ()

    def __post_init__(self):
        if not isinstance(self.paradigms, (list, tuple)) or len(self.paradigms) > 32 or any(not isinstance(p, Paradigm) for p in self.paradigms):
            raise ValueError("At most 32 typed paradigms")
        object.__setattr__(self, "paradigms", tuple(self.paradigms))
        if len({p.name for p in self.paradigms}) != len(self.paradigms):
            raise ValueError("Duplicate paradigm names")

    def to_dict(self):
        return dict(schema_version=1, paradigms=[p.to_dict() for p in sorted(self.paradigms, key=lambda p:p.name)])

    @classmethod
    def from_dict(cls, value):
        _keys(value, ("schema_version", "paradigms"))
        if type(value["schema_version"]) is not int or value["schema_version"] != 1 or not isinstance(value["paradigms"], list):
            raise ValueError("Expected bundle schema version 1")
        return cls(tuple(Paradigm.from_dict(p) for p in value["paradigms"]))

    @property
    def identity(self):
        return sha256(canonical(self.to_dict()).encode()).hexdigest()


def validate_dependencies(bundle):
    """Reject paths that lose a fresh producer after a conditional Monitor update.

    Only the first executed step may rely on runtime admission of an external
    fresh artifact. Later fresh inputs need a producer in this segment.
    """
    for paradigm in bundle.paradigms:
        # State is (known signal constraints, definitely fresh channels, started).
        states = [(dict(paradigm.when), frozenset(), False)]
        for step in paradigm.steps:
            following = []
            for known, fresh, started in states:
                possible = all(k not in known or known[k] == v for k, v in step.when.items())
                guaranteed = all(known.get(k) == v for k, v in step.when.items())
                if not guaranteed:
                    following.append((known, fresh, started))
                if not possible:
                    continue
                if started and not set(step.fresh) <= fresh:
                    raise ValueError(f"{paradigm.name}: conditional path lacks fresh {set(step.fresh)-fresh}")
                updated = {**known, **step.when}
                if step.role == 'monitor':
                    updated = {}  # Monitor can replace every collaboration signal.
                produced = fresh | {CHANNELS[step.role]}
                if step.role == 'solver':
                    produced = frozenset()  # Solver advances the observation.
                following.append((updated, produced, True))
            states = following
