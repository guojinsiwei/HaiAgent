"""Small, inspectable memory shared by the additive experiment arms.

Records carry their conditions and provenance into the prompt. Retrieval is a
deterministic lexical shortlist; it does not claim that a retrieved lesson applies.
TaskMemory is created afresh for each episode and never writes to disk.
"""
from __future__ import annotations

from copy import deepcopy
import re
from typing import Iterable


def _terms(text: str) -> set[str]:
    terms = set(re.findall(r"[a-z0-9_]+", text.casefold()))
    for run in re.findall(r"[\u3400-\u9fff]+", text):
        terms.update(run[index:index + 2] for index in range(max(1, len(run) - 1)))
    return terms


def validate_lesson(record: dict) -> dict:
    """Validate the common content fields without inventing applicability."""
    if not isinstance(record, dict):
        raise ValueError("memory record must be an object")
    result = {}
    for field in ("condition", "lesson", "avoid_when"):
        value = record.get(field)
        if not isinstance(value, str) or (field != "avoid_when" and not value.strip()):
            raise ValueError(f"{field} must be a string; condition and lesson cannot be empty")
        result[field] = value.strip()
    return result


def retrieve_records(records: Iterable[dict], query: str, limit: int = 4) -> list[dict]:
    """Return relevant copies, retaining conditions, exceptions, and sources."""
    if not isinstance(query, str):
        raise ValueError("query must be text")
    if type(limit) is not int or limit < 0:
        raise ValueError("limit must be a non-negative integer")
    query_terms = _terms(query)
    ranked = []
    for index, record in enumerate(records):
        # Exceptions remain visible; an overlapping exception is not evidence
        # that the condition is satisfied or that the lesson should be applied.
        content = validate_lesson(record)
        condition_terms = _terms(content["condition"])
        overlap = len(query_terms & _terms(" ".join(content.values())))
        if overlap:
            score = overlap + len(query_terms & condition_terms)
            ranked.append((score, index, record))
    ranked.sort(key=lambda item: (-item[0], -item[1]))
    return [deepcopy(item[2]) for item in ranked[:limit]]


class TaskMemory:
    def __init__(self, max_items: int = 32):
        if type(max_items) is not int or max_items < 1:
            raise ValueError("max_items must be a positive integer")
        self.max_items = max_items
        self._records: list[dict] = []

    @property
    def records(self) -> list[dict]:
        return deepcopy(self._records)

    def add(self, records: dict | list[dict], *, accepted_steps: set[int]) -> list[dict]:
        """Atomically accept lessons grounded in completed controller transitions.

        The agent supplies accepted_steps from its transition log after executing
        an action. A model-proposed future step cannot become memory evidence.
        """
        if any(type(step) is not int or step < 0 for step in accepted_steps):
            raise ValueError("accepted_steps must contain non-negative integers")
        if isinstance(records, dict):
            records = [records]
        if not isinstance(records, list):
            raise ValueError("records must be a record or list of records")
        accepted = []
        for record in records:
            content = validate_lesson(record)
            steps = record.get("source_steps")
            if (not isinstance(steps, list) or not steps
                    or any(type(step) is not int or step not in accepted_steps for step in steps)):
                raise ValueError("source_steps must refer to accepted transitions")
            accepted.append({**content, "source_steps": sorted(set(steps))})
        updated = deepcopy(self._records)
        for record in accepted:
            identity = tuple(record[key] for key in ("condition", "lesson", "avoid_when"))
            matching = next((old for old in updated if tuple(old[key] for key in
                            ("condition", "lesson", "avoid_when")) == identity), None)
            if matching is not None:
                record["source_steps"] = sorted(set(record["source_steps"] + matching["source_steps"]))
                updated.remove(matching)
            updated.append(record)
        self._records = updated[-self.max_items:]
        return deepcopy(accepted)

    def retrieve(self, query: str, limit: int = 4) -> list[dict]:
        return retrieve_records(self._records, query, limit)
