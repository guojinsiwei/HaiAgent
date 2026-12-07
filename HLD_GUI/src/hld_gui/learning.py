"""Offline proposal and paired validation; serving never changes its own bundle."""
from __future__ import annotations
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import math
from pathlib import Path
from typing import Callable, Mapping, Sequence

from .contracts import Usage
from .schema import Bundle, canonical


@dataclass(frozen=True)
class Feedback:
    task_id: str
    trace: dict
    attribution: str = "unknown"
    split: str = "train"

    def __post_init__(self):
        if (type(self.task_id) is not str or not self.task_id.strip() or not isinstance(self.trace, dict)
                or self.attribution not in {"selection", "coordination", "execution", "unknown"}):
            raise ValueError("Feedback requires a task identity and explicit attribution")
        json.dumps(self.trace, allow_nan=False)


@dataclass(frozen=True)
class Proposal:
    candidate: dict
    hypothesis: str
    usage: Usage
    search: SearchReceipt | None = None


@dataclass(frozen=True)
class Evaluation:
    task_id: str
    bundle_id: str
    score: float | None
    usage: Usage
    status: str = "complete"
    error: str | None = None

    @property
    def valid(self):
        return (self.status == "complete" and self.error is None
                and type(self.score) in (int, float) and math.isfinite(self.score)
                and 0 <= self.score <= 1 and self.usage.tokens is not None)


@dataclass(frozen=True)
class SearchReceipt:
    """All actual optimizer trials, separate from reflection and release checks."""
    engine: str
    training_ids: tuple[str, ...]
    selection_ids: tuple[str, ...]
    trials: tuple[Evaluation, ...]
    selected_id: str

    def __post_init__(self):
        if not isinstance(self.engine, str) or not self.engine.strip():
            raise ValueError("Search engine identity is required")
        for name in ("training_ids", "selection_ids"):
            values = getattr(self, name)
            if not isinstance(values, (tuple, list)) or any(type(t) is not str or not t for t in values):
                raise ValueError("Search task identities must be strings")
            object.__setattr__(self, name, tuple(values))
        if (not isinstance(self.trials, (tuple, list))
                or any(not isinstance(t, Evaluation) or not isinstance(t.usage, Usage) for t in self.trials)):
            raise ValueError("Search requires typed evaluation receipts")
        object.__setattr__(self, "trials", tuple(self.trials))
        if (type(self.selected_id) is not str or len(self.selected_id) != 64
                or any(c not in "0123456789abcdef" for c in self.selected_id)):
            raise ValueError("Search selected_id must be a bundle hash")

    def validate(self, allowed_ids, selected_id):
        pools = (self.training_ids, self.selection_ids)
        if (not self.engine or self.selected_id != selected_id
                or any(not ids or len(set(ids)) != len(ids) for ids in pools)
                or set(pools[0]) & set(pools[1])
                or not set((*pools[0], *pools[1])) <= set(allowed_ids)):
            raise ValueError("Search receipt identity or data split differs")
        if not self.trials or any(not isinstance(t, Evaluation) or not t.valid
                                 or t.task_id not in (*pools[0], *pools[1]) for t in self.trials):
            raise ValueError("Search has incomplete or unknown evaluations")
        evaluated = {t.task_id for t in self.trials if t.bundle_id == selected_id}
        if not set(self.selection_ids) <= evaluated:
            raise ValueError("Selected candidate lacks complete search selection evidence")


@dataclass(frozen=True)
class Gate:
    min_cases: int = 4
    min_token_reduction: float = .05
    max_regressions: int = 0
    max_cost_increase: float = .25

    def __post_init__(self):
        if type(self.min_cases) is not int or self.min_cases < 1:
            raise ValueError("min_cases must be positive")
        if type(self.max_regressions) is not int or self.max_regressions < 0:
            raise ValueError("max_regressions must be nonnegative")
        if (not 0 <= self.min_token_reduction <= 1 or
                not math.isfinite(self.max_cost_increase) or self.max_cost_increase < 0):
            raise ValueError("Invalid cost gate")


@dataclass(frozen=True)
class Stage:
    split: str
    trials: tuple[Evaluation, ...]
    approved: bool
    reason: str


@dataclass(frozen=True)
class LearningResult:
    parent_id: str
    candidate: Bundle | None
    hypothesis: str
    proposal_usage: Usage
    training_ids: tuple[str, ...]
    plan_json: str
    stages: tuple[Stage, ...]
    reason: str
    search: SearchReceipt | None = None

    @property
    def approved(self):
        if (self.reason != "approved" or self.candidate is None or self.proposal_usage.tokens is None
                or self.candidate.identity == self.parent_id
                or tuple(s.split for s in self.stages) != ("development", "confirmation")):
            return False
        try:
            plan = json.loads(self.plan_json)
            gate = Gate(**plan['gate'])
            _splits([Feedback(t, {}) for t in self.training_ids], plan['development'],
                    plan['confirmation'], plan['heldout'], plan['task_groups'], gate)
            if self.search is not None:
                self.search.validate(self.training_ids, self.candidate.identity)
            return all(s.approved and _assess(self.parent_id, self.candidate.identity, s.trials,
                                              plan[s.split], gate)[0] for s in self.stages)
        except (KeyError, ValueError, TypeError, AttributeError):
            return False

    def to_dict(self):
        trials = [t for stage in self.stages for t in stage.trials]
        record = dict(parent_id=self.parent_id,
                    candidate=self.candidate.to_dict() if self.candidate else None,
                    candidate_id=self.candidate.identity if self.candidate else None,
                    hypothesis=self.hypothesis, proposal_usage=asdict(self.proposal_usage),
                    training_ids=list(self.training_ids), plan=json.loads(self.plan_json),
                    stages=[asdict(s) for s in self.stages],
                    approved=self.approved, reason=self.reason,
                    accounting=dict(proposal_tokens=self.proposal_usage.tokens,
                        evaluation_known_tokens=sum((t.usage.input_tokens or 0)+(t.usage.output_tokens or 0) for t in trials),
                        evaluation_unknown_runs=sum(t.usage.tokens is None for t in trials)))
        if self.search is not None:
            record['search'] = asdict(self.search)
            record['accounting'].update(
                search_known_tokens=sum((t.usage.input_tokens or 0)+(t.usage.output_tokens or 0)
                                        for t in self.search.trials),
                search_unknown_runs=sum(not t.usage.known for t in self.search.trials),
                search_evaluations=len(self.search.trials))
        return record


def _splits(training, development, confirmation, heldout, groups, gate):
    sets = [tuple(f.task_id for f in training), tuple(development), tuple(confirmation), tuple(heldout)]
    if not sets[0] or any(f.split != "train" for f in training):
        raise ValueError("Only nonempty training feedback may enter proposals")
    for ids in sets:
        if any(type(x) is not str or not x.strip() for x in ids) or len(set(ids)) != len(ids):
            raise ValueError("Task identities must be unique nonempty strings within each split")
    if any(len(ids) < gate.min_cases for ids in sets[1:3]):
        raise ValueError("Development and confirmation each require min_cases")
    for i, left in enumerate(sets):
        for right in sets[i+1:]:
            if set(left) & set(right):
                raise ValueError("Training, development, confirmation and heldout must be disjoint")
            if groups is not None:
                if any(t not in groups or not groups[t] for t in (*left, *right)):
                    raise ValueError("task_groups must cover every supplied task")
                if {groups[t] for t in left} & {groups[t] for t in right}:
                    raise ValueError("Task family leakage across splits")


def _assess(parent_id, candidate_id, trials, ids, gate):
    old = {t.task_id: t for t in trials if t.bundle_id == parent_id}
    new = {t.task_id: t for t in trials if t.bundle_id == candidate_id}
    if len(trials) != 2*len(ids) or set(old) != set(ids) or set(new) != set(ids):
        return False, "incomplete_pairs"
    if not all(t.valid for t in trials):
        return False, "invalid_or_unknown_evaluation"
    a, b = [old[t] for t in ids], [new[t] for t in ids]
    sa, sb = sum(t.score for t in a), sum(t.score for t in b)
    if (sb < sa or sum(t.score == 1 for t in b) < sum(t.score == 1 for t in a)
            or sum(new[t].score < old[t].score for t in ids) > gate.max_regressions):
        return False, "quality_regression"
    ca, cb = sum(t.usage.tokens for t in a), sum(t.usage.tokens for t in b)
    if sb > sa:
        return (True, "quality_gain") if cb <= ca*(1+gate.max_cost_increase) else (False, "cost_increase")
    return ((True, "cost_reduction") if cb < ca and cb <= ca*(1-gate.min_token_reduction)
            else (False, "no_verified_gain"))


def learn(parent: Bundle, training: Sequence[Feedback], development: Sequence[str],
          confirmation: Sequence[str], propose: Callable[[dict], Proposal],
          evaluate: Callable[[str, Bundle, str], Evaluation], *, gate: Gate = Gate(),
          heldout_ids: Sequence[str] = (), task_groups: Mapping[str, str] | None = None,
          out: Path | None = None, study=None) -> LearningResult:
    """Evaluate one proposed bundle; publication is a separate registry operation.

    Evaluators own fresh environments, official scoring and cleanup. Their error
    or unknown usage blocks acceptance and is never automatically retried here.
    The gate is a selection rule, not a statistical confidence guarantee.
    A Study persists the protocol and one learning attempt across output paths.
    Without one this is a local validation primitive, not a protected study.
    """
    training = tuple(training)
    development, confirmation = tuple(development), tuple(confirmation)
    _splits(training, development, confirmation, heldout_ids, task_groups, gate)
    if study is not None:
        protocol = study.protocol
        if list(heldout_ids) != protocol['splits']['test'] or task_groups != protocol['groups']:
            raise ValueError("Heldout or family metadata differs from the frozen study")
    destination = Path(out) if out is not None else None
    if destination:
        destination.mkdir(parents=True, exist_ok=False)
    if study is not None:
        study.begin_learning(parent.identity, [f.task_id for f in training],
                             development, confirmation, asdict(gate))
    state = dict(parent=parent.to_dict(), training=[asdict(f) for f in training])
    state = json.loads(json.dumps(state, allow_nan=False))  # Callback cannot mutate input evidence.
    plan_json = canonical(dict(development=list(development), confirmation=list(confirmation),
        heldout=list(heldout_ids), task_groups=dict(task_groups) if task_groups is not None else None,
        gate=asdict(gate), training_sha256=sha256(canonical(state['training']).encode()).hexdigest(),
        **({'study_id': study.identity} if study is not None else {})))
    if destination:
        (destination/'plan.json').write_text(plan_json, encoding='utf-8')
        (destination/'proposal-input.json').write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
    candidate, hypothesis, usage, stages, search = None, "", Usage(None, None), [], None

    def finish(reason):
        result = LearningResult(parent.identity, candidate, hypothesis, usage,
                                tuple(f.task_id for f in training), plan_json, tuple(stages), reason, search)
        if destination:
            (destination/'result.json').write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding='utf-8')
        if study is not None:
            study.finish_learning(result)
        return result

    try:
        proposal = propose(state)
    except Exception as exc:
        if isinstance(getattr(exc, 'usage', None), Usage):
            usage = exc.usage
        if isinstance(getattr(exc, 'search', None), SearchReceipt):
            search = exc.search
        return finish("proposal_error:" + type(exc).__name__)
    if not isinstance(proposal, Proposal) or not isinstance(proposal.usage, Usage):
        return finish("invalid_proposal_receipt")
    usage = proposal.usage
    if proposal.search is not None and not isinstance(proposal.search, SearchReceipt):
        return finish("invalid_search_receipt")
    search = proposal.search
    hypothesis = proposal.hypothesis if type(proposal.hypothesis) is str else ""
    if usage.tokens is None:
        return finish("unknown_proposal_usage")
    if type(hypothesis) is not str or not hypothesis.strip():
        return finish("missing_hypothesis")
    try:
        candidate = Bundle.from_dict(proposal.candidate)
    except (ValueError, TypeError, KeyError) as exc:
        return finish("invalid_candidate:" + type(exc).__name__)
    if search is not None:
        try:
            search.validate((f.task_id for f in training), candidate.identity)
        except (ValueError, TypeError, AttributeError):
            return finish("invalid_search_receipt")
    if candidate.identity == parent.identity:
        return finish("unchanged_candidate")
    if study is not None:
        study.freeze_candidate(candidate.identity, hypothesis)
    for stage_index, (split, ids) in enumerate((("development", development), ("confirmation", confirmation))):
        trials = []
        for index, task_id in enumerate(ids):
            pair = (parent, candidate) if (index+stage_index) % 2 == 0 else (candidate, parent)
            for bundle in pair:
                if study is not None:
                    study.claim_evaluation(task_id, bundle.identity, split)
                try:
                    trial = evaluate(task_id, bundle, split)
                    if not isinstance(trial, Evaluation) or not isinstance(trial.usage, Usage):
                        raise ValueError("Evaluator receipt differs")
                    if trial.task_id != task_id or trial.bundle_id != bundle.identity:
                        trial = Evaluation(task_id, bundle.identity, None, trial.usage, "error", "identity_mismatch")
                    elif type(trial.score) not in (int, float) or not math.isfinite(trial.score) or not 0 <= trial.score <= 1:
                        trial = Evaluation(task_id, bundle.identity, None, trial.usage, "error", "invalid_score")
                except Exception as exc:
                    measured = getattr(exc, 'usage', None)
                    trial = Evaluation(task_id, bundle.identity, None,
                        measured if isinstance(measured, Usage) else Usage(None, None), "error", type(exc).__name__)
                trials.append(trial)
                if study is not None:
                    study.record_evaluation(trial, split)
                if destination:
                    with (destination/'evaluations.jsonl').open('a', encoding='utf-8') as stream:
                        stream.write(json.dumps(dict(split=split, **asdict(trial)), ensure_ascii=False)+"\n")
                if not trial.valid:
                    stages.append(Stage(split, tuple(trials), False, "invalid_or_unknown_evaluation"))
                    return finish(split + ":invalid_or_unknown_evaluation")
        approved, reason = _assess(parent.identity, candidate.identity, trials, ids, gate)
        stages.append(Stage(split, tuple(trials), approved, reason))
        if not approved:
            return finish(split + ":" + reason)
    return finish("approved")
