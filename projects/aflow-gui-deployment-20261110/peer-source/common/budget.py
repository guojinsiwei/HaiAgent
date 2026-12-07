"""Shared reservations prevent parallel calls from overshooting token limits."""
from dataclasses import dataclass
import math
import threading
import time


class BudgetStop(RuntimeError):
    pass


class UnknownRequest(RuntimeError):
    """A transmitted request may have been billed; never retry automatically."""


@dataclass
class Limits:
    calls: int
    tokens: int
    episodes: int
    seconds: float

    def __post_init__(self):
        if any(type(x) is not int or x <= 0 for x in (self.calls, self.tokens, self.episodes)):
            raise ValueError("Call, token and episode limits must be explicit positive integers")
        if type(self.seconds) not in (int, float) or not math.isfinite(self.seconds) or self.seconds <= 0:
            raise ValueError("A finite positive time limit is required")


class Budget:
    def __init__(self, limits, journal):
        self.limits = limits
        self.journal = journal
        self.calls = self.tokens = self.episodes = 0
        self.deadline = time.monotonic() + limits.seconds
        self.lock = threading.RLock()
        self.pending = {}
        self.quarantined = False

    def check(self):
        if self.quarantined:
            raise UnknownRequest("Unresolved request: stop and reconcile its usage before continuing")
        if time.monotonic() >= self.deadline:
            raise BudgetStop("Total wall-time limit reached")

    def reserve(self, request_id, tokens):
        with self.lock:
            self.check()
            if request_id in self.pending or tokens <= 0:
                raise ValueError("Invalid or duplicate reservation")
            if self.calls + 1 > self.limits.calls or self.tokens + tokens > self.limits.tokens:
                raise BudgetStop("Model call/token limit reached before dispatch")
            self.journal.emit("request_reserved", request_id=request_id, tokens=tokens)
            self.calls += 1
            self.tokens += tokens
            self.pending[request_id] = tokens

    def settle(self, request_id, actual_tokens):
        with self.lock:
            reserved = self.pending.pop(request_id)
            if actual_tokens < 0 or actual_tokens > reserved:
                self.quarantined = True
                if actual_tokens >= 0:
                    self.tokens += actual_tokens - reserved
                self.journal.emit("usage_bound_violation", request_id=request_id, reserved=reserved, actual=actual_tokens)
                raise UnknownRequest("Provider usage exceeds reserved bound; run quarantined")
            self.tokens -= reserved - actual_tokens
            self.journal.emit("request_settled", request_id=request_id, tokens=actual_tokens)

    def unknown(self, request_id):
        with self.lock:
            self.quarantined = True
            self.journal.emit("request_unknown", request_id=request_id, reserved=self.pending.get(request_id))

    def episode(self):
        with self.lock:
            self.check()
            if self.episodes >= self.limits.episodes:
                raise BudgetStop("Optimization episode limit reached")
            self.episodes += 1
            self.journal.emit("episode_reserved", number=self.episodes)

    def snapshot(self):
        return dict(calls=self.calls, tokens=self.tokens, episodes=self.episodes,
                    pending=self.pending.copy(), quarantined=self.quarantined)
