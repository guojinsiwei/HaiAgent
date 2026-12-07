"""Structural SDK contracts. Adapters implement these without inheriting SAGE classes."""
from typing import Protocol, runtime_checkable

from .actions import Action
from .core import Reply


class Model(Protocol):
    """Return a Reply with provider usage; images contain labeled original PNG bytes.

    An optional settings attribute must match the run's Settings. Factories used
    by run_case may provide close(); run() borrows both model and environment.
    """
    def complete(self, role: str, state: dict, images: list[tuple[str, bytes]]) -> Reply: ...


@runtime_checkable
class DeadlineAware(Protocol):
    """Optional model capability: apply an absolute time.monotonic() deadline."""
    def set_deadline(self, deadline: float) -> None: ...


class Environment(Protocol):
    """A GUI adapter returns PNGs and executes one validated Action per call.

    execute() returns only after acknowledgement and raises on uncertain/failed
    delivery. Runtime counts successful calls and never retries unknown input.
    Terminal actions are handled by the runtime and benchmark adapter.
    """
    def observe(self) -> bytes: ...

    def execute(self, action: Action) -> None: ...
