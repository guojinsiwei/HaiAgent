"""The host owns task semantics, GUI actions, role implementations and scoring."""
from dataclasses import dataclass, field
from typing import Callable, Mapping, Protocol


@dataclass(frozen=True)
class Usage:
    input_tokens: int | None
    output_tokens: int | None

    def __post_init__(self):
        if any(v is not None and (type(v) is not int or v < 0) for v in (self.input_tokens, self.output_tokens)):
            raise ValueError("Usage must be nonnegative integers or explicit unknown")

    @property
    def known(self):
        return self.input_tokens is not None and self.output_tokens is not None

    @property
    def tokens(self):
        return self.input_tokens + self.output_tokens if self.known else None


@dataclass(frozen=True)
class Observation:
    task_id: str
    task: str
    revision: int
    signals: Mapping[str, bool] = field(default_factory=dict)
    data: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Artifact:
    role: str
    revision: int
    value: dict


@dataclass(frozen=True)
class RoleRequest:
    role: str
    observation: Observation
    artifacts: Mapping[str, Artifact]
    bundle_id: str
    paradigm: str
    step: int
    deadline: float


@dataclass(frozen=True)
class RoleReply:
    value: dict
    revision: int
    usage: Usage
    signals: Mapping[str, bool] = field(default_factory=dict)
    accepted: bool | None = None


class Host(Protocol):
    def observe(self) -> Observation:
        """Return task identity and a monotonic observation revision; no task reset."""
        ...

    def invoke(self, request: RoleRequest) -> RoleReply:
        """Execute exactly this role, obey deadline; Solver owns GUI acknowledgement.

        No hidden retry or additional project roles. Return aggregate known usage
        for the invocation, or explicit unknown. Critic acceptance is internal;
        the host's official evaluator remains the only benchmark score source.
        """
        ...


@dataclass
class FunctionHost:
    """Wrap an existing agent through callbacks, without subclassing its code."""
    observation: Callable[[], Observation]
    invocation: Callable[[RoleRequest], RoleReply]

    def observe(self):
        return self.observation()

    def invoke(self, request):
        return self.invocation(request)
