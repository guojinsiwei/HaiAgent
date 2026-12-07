"""Propose evidence-driven Planner routing changes and audit them on paired tasks."""

from __future__ import annotations

import json
import math
import os
import tempfile
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class Policy:
    stall_limit: int = 2
    replan_on_revisit: bool = False

    def __post_init__(self):
        if type(self.stall_limit) is not int or not 1 <= self.stall_limit <= 5:
            raise ValueError("stall_limit must be an integer from 1 to 5")
        if type(self.replan_on_revisit) is not bool:
            raise ValueError("replan_on_revisit must be boolean")

    def should_plan(self, stalled_steps: int, feedback: str = "none") -> bool:
        if type(stalled_steps) is not int or stalled_steps < 0:
            raise ValueError("stalled_steps must be a nonnegative integer")
        if feedback not in ("none", "changed", "unchanged", "revisit"):
            raise ValueError("unknown GUI feedback")
        return stalled_steps >= self.stall_limit or (self.replan_on_revisit and feedback == "revisit")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def load(cls, path: str | Path) -> Policy:
        record = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        # A plain configuration, an evaluation proposal, or a promoted policy.
        config = record.get("policy", record.get("candidate", record))
        return cls(**config)


@dataclass(frozen=True)
class Decision:
    stalled_steps: int
    action: str
    feedback: str = "none"


@dataclass(frozen=True)
class Trial:
    """One terminal benchmark result with the observed, policy-controlled routing decisions."""

    task_id: str
    split: str
    policy: Policy
    score: float | None
    tokens: int | None
    decisions: tuple[Decision, ...]
    comparison_key: str

    def __post_init__(self):
        if not isinstance(self.task_id, str) or not self.task_id.strip():
            raise ValueError("missing task_id")
        if not isinstance(self.comparison_key, str) or not self.comparison_key.strip():
            raise ValueError("missing run comparison key")
        if self.split not in {"train", "validation", "test"}:
            raise ValueError("unknown split")
        if self.score is not None and (type(self.score) not in (int, float) or not 0 <= self.score <= 1):
            raise ValueError("score must be a benchmark score in [0, 1] or null")
        if self.tokens is not None and (type(self.tokens) is not int or self.tokens < 0):
            raise ValueError("tokens must be a nonnegative integer or null")
        for step in self.decisions:
            action = "plan" if self.policy.should_plan(step.stalled_steps, step.feedback) else "continue"
            if step.action != action:
                raise ValueError(f"{self.task_id}: decision contradicts recorded policy")

    @classmethod
    def from_dict(cls, record: dict) -> Trial:
        return cls(
            task_id=record["task_id"], split=record["split"], policy=Policy(**record["policy"]),
            score=record["score"], tokens=record["tokens"],
            decisions=tuple(Decision(**step) for step in record["decisions"]),
            comparison_key=record["comparison_key"],
        )


def _index(trials: Iterable[Trial], split: str, policy: Policy) -> dict[str, Trial]:
    indexed = {}
    for trial in trials:
        if trial.split != split or trial.policy != policy or trial.task_id in indexed:
            raise ValueError(f"{trial.task_id}: wrong split, wrong policy, or duplicate result")
        indexed[trial.task_id] = trial
    return indexed


@dataclass(frozen=True)
class Proposal:
    parent: Policy
    candidate: Policy
    training_ids: tuple[str, ...]
    reason: str
    supporting_ids: tuple[str, ...]

    def to_dict(self) -> dict:
        return asdict(self)


def propose(parent: Policy, training: Iterable[Trial]) -> Proposal | None:
    """Test one change observed to affect a routing decision in a training episode."""
    rows = _index(training, "train", parent)
    limit = parent.stall_limit
    hypotheses = []
    if not parent.replan_on_revisit:
        hypotheses.append((replace(parent, replan_on_revisit=True), False,
                           "Unsolved tasks continued after returning to a recent view."))
    if limit > 1:
        hypotheses.append((replace(parent, stall_limit=limit - 1), False,
                           "Unsolved tasks continued at the proposed planning threshold."))
    if limit < 5:
        hypotheses.append((replace(parent, stall_limit=limit + 1), True,
                           "Solved tasks used a planning call at the current threshold."))
    for candidate, solved, reason in hypotheses:
        support = []
        for row in rows.values():
            if row.score is None or (row.score == 1) != solved:
                continue
            if any(candidate.should_plan(step.stalled_steps, step.feedback) != (step.action == "plan")
                   for step in row.decisions):
                support.append(row.task_id)
        if support:
            return Proposal(parent, candidate, tuple(sorted(rows)), reason, tuple(sorted(support)))
    return None


@dataclass(frozen=True)
class Review:
    approved: bool
    reason: str
    covered_tasks: tuple[str, ...] = ()
    parent_score_sum: float | None = None
    candidate_score_sum: float | None = None
    parent_tokens: int | None = None
    candidate_tokens: int | None = None


def review(proposal: Proposal, baseline: Iterable[Trial], candidate: Iterable[Trial]) -> Review:
    """Both sides must take opposite routes for the same observed condition on a paired task."""
    old = _index(baseline, "validation", proposal.parent)
    new = _index(candidate, "validation", proposal.candidate)
    if not old or old.keys() != new.keys():
        return Review(False, "Both policies require the same nonempty set of validation tasks.")
    if any(parent_run.comparison_key != new[task].comparison_key for task, parent_run in old.items()):
        return Review(False, "Paired runs have different task or execution configurations.")
    if set(proposal.training_ids).intersection(old):
        return Review(False, "Validation tasks overlap the training tasks.")
    if any(row.score is None or row.tokens is None for batch in (old, new) for row in batch.values()):
        return Review(False, "Every paired run needs a complete benchmark score and token count.")

    covered = []
    for task, parent_run in old.items():
        parent_routes = {(d.stalled_steps, d.feedback): d.action for d in parent_run.decisions}
        candidate_routes = {(d.stalled_steps, d.feedback): d.action for d in new[task].decisions}
        if any(parent_routes[state] != candidate_routes[state]
               for state in parent_routes.keys() & candidate_routes.keys()):
            covered.append(task)
    if not covered:
        return Review(False, "Paired traces never exercised both sides of the routing change.")

    old_score, new_score = (math.fsum(row.score for row in batch.values()) for batch in (old, new))
    old_tokens, new_tokens = (sum(row.tokens for row in batch.values()) for batch in (old, new))
    approved = (new_score >= old_score and new_tokens <= old_tokens
                and (new_score > old_score or new_tokens < old_tokens))
    reason = ("Improved within the paired score and token constraints." if approved
              else "Require an improvement with no aggregate score loss or token increase.")
    return Review(approved, reason, tuple(sorted(covered)), old_score, new_score, old_tokens, new_tokens)


def register(proposal: Proposal, baseline: Iterable[Trial], candidate: Iterable[Trial],
             path: str | Path) -> Review:
    """Publish an immutable, replayable approval receipt. An identical retry is safe."""
    parent_runs = sorted(baseline, key=lambda run: run.task_id)
    candidate_runs = sorted(candidate, key=lambda run: run.task_id)
    result = review(proposal, parent_runs, candidate_runs)
    if not result.approved:
        return result
    receipt = {
        "schema_version": 1, "policy": proposal.candidate.to_dict(), "proposal": proposal.to_dict(),
        "review": asdict(result), "baseline_trials": [asdict(row) for row in parent_runs],
        "candidate_trials": [asdict(row) for row in candidate_runs],
    }
    data = (json.dumps(receipt, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, tempname = tempfile.mkstemp(dir=target.parent)
    temporary = Path(tempname)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        try:
            # Windows rename is atomic and refuses an existing destination.
            # POSIX rename replaces it; link provides the exclusive commit there.
            if os.name == "nt":
                temporary.rename(target)
            else:
                os.link(temporary, target)
        except FileExistsError:
            if target.read_bytes() != data:
                raise
    finally:
        temporary.unlink(missing_ok=True)
    return result
