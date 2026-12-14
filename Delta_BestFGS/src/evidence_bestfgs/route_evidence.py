"""Task-scoped measurements used to order search branches on the same workspace."""

from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass


Scalar = bool | int | float | str
Conditions = tuple[tuple[str, Scalar], ...]
PREFIX = "MCTS_OBSERVATION "


def _scalar(value):
    return type(value) in (bool, int, str) or (type(value) is float and math.isfinite(value))


def _key(value):
    return isinstance(value, str) and bool(value.strip())


def normalize_conditions(value) -> Conditions:
    """All conditions are conjunctive. Never silently drop an invalid prerequisite."""
    if not isinstance(value, dict) or not all(_key(k) and _scalar(v) for k, v in value.items()):
        return ()
    return tuple(sorted(value.items()))


def normalize_observation_keys(value) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)) or not all(_key(k) for k in value):
        return ()
    return tuple(dict.fromkeys(value))


def _typed(value):
    # In Python True == 1; a JSON boolean is a different measurement from a number.
    return (bool if type(value) is bool else str if type(value) is str else int, value)


def _unique_fields(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate observation field")
        obj[key] = value
    return obj


def _observation(line):
    if not line.startswith(PREFIX):
        return None
    try:
        record = json.loads(line[len(PREFIX):], object_pairs_hook=_unique_fields)
    except (ValueError, RecursionError):
        return None
    if (isinstance(record, dict) and set(record) == {"key", "value"}
            and _key(record["key"]) and _scalar(record["value"])):
        return record["key"], record["value"]


def _clip(text, limit=96):
    return text if len(text) <= limit else text[:limit-1] + "…"


def _source(command):
    return (tuple(command.argv), command.cwd, command.stdin)


@dataclass(frozen=True)
class _Observation:
    number: int
    fingerprint: str
    key: str
    value: Scalar
    argv: tuple[str, ...]
    cwd: str
    stdin: str | None
    line: str

    @property
    def id(self):
        return f"E{self.number}"


def _verdict(votes):
    counts = Counter(_typed(row.value) for row in votes.values())
    winners = counts.most_common(2)
    if len(winners) == 1 or winners[0][1] > winners[1][1]:
        return winners[0][0]
    return None


class RouteEvidence:
    """One instance per task; only measured observations enter the vote."""

    def __init__(self):
        self._votes = {}
        self._history = {}
        self._seen_events = set()

    def observe(self, outcome) -> list[str]:
        fp = outcome.parent_snapshot.fingerprint
        declared = set(normalize_observation_keys(getattr(outcome.action, "observation_keys", ())))
        if (not declared or outcome.action.intent != "explore" or not fp
                or fp != outcome.resulting_snapshot.fingerprint
                or not (outcome.commands_succeeded and outcome.validation_succeeded)):
            return []
        added = []
        started = getattr(outcome, "started_at", None)
        snapshot_id = getattr(outcome.resulting_snapshot, "snapshot_id", None)
        for index, result in enumerate(outcome.command_results):
            source = _source(result.command)
            for lineno, line in enumerate(result.stdout.split("\n")):
                line = line.removesuffix("\r")
                parsed = _observation(line)
                if parsed is None:
                    continue
                key, value = parsed
                if key not in declared:
                    continue
                if started is not None:
                    # A replay of an earlier execution must not revive its superseded vote.
                    event = (fp, snapshot_id, started, index, lineno, source, key, _typed(value))
                    if event in self._seen_events:
                        continue
                    self._seen_events.add(event)
                votes = self._votes.setdefault(fp, {}).setdefault(key, {})
                previous = votes.get(source)
                if previous and _typed(previous.value) == _typed(value):
                    continue
                row = _Observation(len(self._history) + 1, fp, key, value, *source, line)
                self._history[row.id] = row
                votes[source] = row
                added.append(row.id)
        return added

    def rank(self, fingerprint: str, conditions: Conditions) -> int:
        known = self._votes.get(fingerprint, {})
        supported = bool(conditions)
        for key, expected in conditions:
            verdict = _verdict(known[key]) if key in known else None
            if verdict is None:
                supported = False
            elif verdict != _typed(expected):
                return -1
        return int(supported)

    def needs_recheck(self, fingerprint: str, keys: tuple[str, ...]) -> bool:
        by_key = self._votes.get(fingerprint, {})
        return any(key in by_key and _verdict(by_key[key]) is None for key in keys)

    def recheck_keys(self, fingerprint: str, action) -> tuple[str, ...]:
        if action.intent != "explore":
            return ()
        by_key = self._votes.get(fingerprint, {})
        eligible = []
        for key in normalize_observation_keys(getattr(action, "observation_keys", ())):
            votes = by_key.get(key)
            if votes and _verdict(votes) is None and any(_source(cmd) not in votes for cmd in action.commands):
                eligible.append(key)
        return tuple(eligible)

    def can_recheck(self, fingerprint: str, action) -> bool:
        return bool(self.recheck_keys(fingerprint, action))

    def panel(self, fingerprint: str) -> dict:
        by_key = self._votes.get(fingerprint, {})
        recent = sorted(by_key.items(), key=lambda pair: max(r.number for r in pair[1].values()),
                        reverse=True)
        rows = []
        for key, votes in recent[:8]:
            verdict = _verdict(votes)
            current = sorted(votes.values(), key=lambda r: r.number, reverse=True)
            value = verdict[1] if verdict is not None else None
            # Keep a representative reference for the winning measurement even if older.
            if verdict is not None:
                witness = next(r for r in current if _typed(r.value) == verdict)
                current = [witness, *(r for r in current if r is not witness)]
            if isinstance(value, str):
                value = _clip(value)
            elif type(value) is int and value.bit_length() > 300:
                value = f"<{value.bit_length()}-bit integer>"
            rows.append({"key": _clip(key), "status": "supported" if verdict else "contested",
                         "value": value, "evidence_ids": [r.id for r in current[:4]],
                         "sources": len(votes)})
        return {"observations": rows, "omitted": len(by_key) - len(rows)}

    def recall(self, evidence_id: str) -> dict | None:
        row = self._history.get(evidence_id)
        if row is None:
            return None
        return {"id": row.id, "fingerprint": row.fingerprint, "key": row.key, "value": row.value,
                "command": {"argv": list(row.argv), "cwd": row.cwd, "stdin": row.stdin},
                "line": row.line}
