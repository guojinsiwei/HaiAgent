"""Single-task mini-SWE-agent bridge. All external operations use the caller's callbacks."""
import json
from pathlib import Path
from subprocess import TimeoutExpired
from typing import Callable

from .upstream.default import DefaultAgent, NonTerminatingException, TerminatingException


_CONFIG = json.loads(Path(__file__).with_name("agent.json").read_text(encoding="utf-8"))


class _CallbackFailure(Exception):
    """Keep external errors distinct from exceptions used by DefaultAgent for control flow."""


def _call(fn, *args):
    try:
        return fn(*args)
    except (TimeoutError, TimeoutExpired, NonTerminatingException, TerminatingException) as exc:
        raise _CallbackFailure() from exc


class _Model:
    def __init__(self, query):
        self._query = query
        self.n_calls = 0
        self.cost = 0.0  # Billing and cost limits live in the external query callback.

    def query(self, messages):
        index = self.n_calls
        self.n_calls += 1
        text = _call(self._query, [dict(message) for message in messages], index)
        if not isinstance(text, str) or not text.strip():
            raise ValueError("query must return nonempty assistant text")
        return {"content": text}

    def get_template_vars(self):
        return {}


class _Environment:
    def __init__(self, execute):
        self._execute = execute

    def execute(self, command):
        result = _call(self._execute, command)
        if (not isinstance(result, dict) or not isinstance(result.get("output"), str)
                or type(result.get("returncode")) is not int):
            raise ValueError("execute must return output: str and returncode: int")
        return result

    def get_template_vars(self):
        return {}


def solve(goal: str, memory: str, query: Callable, execute: Callable, limit: int) -> dict:
    """Run the upstream loop once. The callback owns all billing and environment isolation."""
    if type(limit) is not int or limit < 1:
        raise ValueError("limit must be a positive integer")
    if not isinstance(goal, str) or not goal.strip() or not isinstance(memory, str):
        raise ValueError("goal must be nonempty text and memory must be a string")
    model = _Model(query)
    agent = DefaultAgent(model, _Environment(execute), **(_CONFIG | {"step_limit": limit, "cost_limit": 0.0}))
    try:
        status, result = agent.run(goal, selected_memory=memory)
    except _CallbackFailure as exc:
        raise exc.__cause__ from None
    return {"status": status, "patch": result if status == "Submitted" else "",
            "steps": model.n_calls, "messages": agent.messages}
