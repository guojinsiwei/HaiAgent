"""Finite, explicit resource limits checked before side effects."""
import math
import threading


class BudgetExceeded(RuntimeError):
    """The requested operation would exceed a configured limit."""


class Budget:
    def __init__(self, limits: dict):
        if not isinstance(limits, dict):
            raise ValueError("limits must be a dictionary")
        self._limits = dict(limits)
        for resource, amount in self._limits.items():
            if not isinstance(resource, str) or not resource:
                raise ValueError("resource names must be nonempty strings")
            self._number(amount)
        self._used = {resource: 0 for resource in limits}
        self._lock = threading.RLock()

    @staticmethod
    def _number(amount):
        if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount) or amount < 0:
            raise ValueError("budget amounts must be finite nonnegative numbers")

    def consume(self, resource, amount=1):
        self.consume_many({resource: amount})

    def consume_many(self, amounts):
        """Atomically reserve several resources before a single operation."""
        with self._lock:
            for resource, amount in amounts.items():
                self._number(amount)
                if resource not in self._limits:
                    raise BudgetExceeded("unconfigured resource: " + str(resource))
                if self._used[resource] + amount > self._limits[resource]:
                    raise BudgetExceeded(resource + " budget exhausted")
            for resource, amount in amounts.items():
                self._used[resource] += amount

    def snapshot(self):
        with self._lock:
            return {"limits": dict(self._limits), "used": dict(self._used)}

    def restore(self, snapshot):
        """Hydrate a durable snapshot without ever resetting consumed resources."""
        with self._lock:
            if not isinstance(snapshot, dict) or snapshot.get("limits") != self._limits:
                raise ValueError("restored budget limits must match")
            used = snapshot.get("used")
            if not isinstance(used, dict) or set(used) != set(self._limits):
                raise ValueError("restored budget resources must match")
            for resource, amount in used.items():
                self._number(amount)
                if amount < self._used[resource] or amount > self._limits[resource]:
                    raise ValueError("restored usage must be monotonic and within limits")
            self._used = dict(used)
