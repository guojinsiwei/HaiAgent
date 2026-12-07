"""Optional GEPA search proposer; runtime and publication remain HLD_GUI owned.

Requires the tested extra ``gepa==0.1.4`` only when a search starts. The caller
supplies model and GUI callbacks; neither credentials nor retry policy live here.
"""
from dataclasses import asdict
from importlib.metadata import version
import json
import random
from pathlib import Path

from .contracts import Usage
from .learning import Evaluation, Feedback, Proposal, SearchReceipt
from .schema import Bundle, canonical, validate_dependencies


GEPA_VERSION = "0.1.4"


class _CoverageSampler:
    """One seeded permutation consumed without gaps through GEPA's public hook."""
    def __init__(self, size, seed):
        self.size, self.rng, self.pending = size, random.Random(seed), []

    def next_minibatch_ids(self, loader, state):
        if not self.pending:
            self.pending = list(loader.all_ids())
            self.rng.shuffle(self.pending)
        batch, self.pending = self.pending[:self.size], self.pending[self.size:]
        return batch


class SearchError(RuntimeError):
    """Failed search with separately retained reflection and evaluation usage."""

    def __init__(self, kind, usage, search):
        self.usage, self.search = usage, search
        super().__init__("GEPA search failed: " + kind)


def _sum_usage(items):
    def total(field):
        values = [getattr(item, field) for item in items]
        return sum(values) if all(value is not None for value in values) else None
    return Usage(total("input_tokens"), total("output_tokens"))


def _decode(candidate):
    if not isinstance(candidate, dict) or set(candidate) != {"bundle"}:
        raise ValueError("Expected exactly one bundle component")
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result
    def constant(_):
        raise ValueError("Non-finite JSON")
    return Bundle.from_dict(json.loads(candidate["bundle"], object_pairs_hook=pairs,
                                      parse_constant=constant))


class GEPAProposer:
    """A callable proposer for ``learn`` with isolated internal search splits.

    Both ID lists must belong to learn's training Feedback pool. ``propose`` is
    the existing state -> Proposal model callback. ``evaluate`` receives
    (task_id, Bundle, search_train|search_selection) and returns (Evaluation,
    JSON trace). It owns fresh environments, scoring, cleanup and real usage.

    Reflection tokens are Proposal.usage; all search trials are Proposal.search.
    Official score drives search with a small efficiency tie-break only for
    successful tasks. Independent learn gates still decide acceptance. Each
    instance runs once; an existing output directory is never resumed silently.
    """

    def __init__(self, propose, evaluate, *, training_ids, selection_ids,
                 max_evaluations=40, max_proposals=8, minibatch_size=2, seed=0, out=None,
                 require_full_coverage=False):
        self._training_ids, self._selection_ids = tuple(training_ids), tuple(selection_ids)
        for ids in (self.training_ids, self.selection_ids):
            if (not ids or any(type(t) is not str or not t.strip() for t in ids)
                    or len(set(ids)) != len(ids)):
                raise ValueError("Search splits require unique nonempty task IDs")
        if set(self.training_ids) & set(self.selection_ids):
            raise ValueError("Search training and selection must be disjoint")
        if type(minibatch_size) is not int or not 1 <= minibatch_size <= len(self.training_ids):
            raise ValueError("Invalid reflection minibatch size")
        if (type(max_evaluations) is not int
                or max_evaluations < 2 * (minibatch_size + len(self.selection_ids))):
            raise ValueError("Evaluation allowance must cover the seed and one complete iteration")
        if type(seed) is not int or not callable(propose) or not callable(evaluate):
            raise ValueError("Expected integer seed and callable model/evaluator")
        if type(max_proposals) is not int or max_proposals < 1:
            raise ValueError("max_proposals must be positive")
        self.propose, self.evaluator = propose, evaluate
        self.max_evaluations, self.minibatch_size, self.seed = max_evaluations, minibatch_size, seed
        self.max_proposals = max_proposals
        self.require_full_coverage = require_full_coverage
        if type(require_full_coverage) is not bool:
            raise ValueError("Coverage requirement must be boolean")
        if require_full_coverage:
            rounds = (len(self.training_ids) + minibatch_size - 1) // minibatch_size
            if max_proposals < rounds or max_evaluations < len(self.selection_ids) + rounds*(2*minibatch_size+len(self.selection_ids)):
                raise ValueError("Full coverage requires enough proposals and paired evaluation allowance")
        self.out = Path(out) if out is not None else None
        self._started, self._fatal = False, None
        self._trials, self._usages, self._hypotheses = [], [], {}
        self._reflected = set()
        self.receipt = None

    @property
    def training_ids(self):
        return self._training_ids

    @property
    def selection_ids(self):
        return self._selection_ids

    def _record(self, kind, **data):
        if self.out:
            with (self.out / "events.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(canonical(dict(kind=kind, **data)) + "\n")

    def _snapshot(self, selected):
        return SearchReceipt("gepa==" + GEPA_VERSION, self.training_ids, self.selection_ids,
                             tuple(self._trials), selected)

    def __call__(self, state):
        if self._started:
            raise ValueError("A GEPAProposer is single-use; preserve prior search records")
        if version("gepa") != GEPA_VERSION:
            raise ValueError("Install the tested gepa==" + GEPA_VERSION)
        from gepa import optimize
        parent = Bundle.from_dict(state["parent"])
        feedback = [Feedback(**item) for item in state["training"]]
        allowed = {item.task_id for item in feedback if item.split == "train"}
        if (len(allowed) != len(feedback)
                or not set(self.training_ids + self.selection_ids) <= allowed):
            raise ValueError("GEPA may consume only the supplied training pool")
        self._initial = {item.task_id: item for item in feedback if item.task_id in self.training_ids}
        if self.out:
            self.out.mkdir(parents=True, exist_ok=False)
        self._started = True
        selected = parent
        try:
            self._record("start", parent_id=parent.identity, training_ids=self.training_ids,
                         selection_ids=self.selection_ids, seed=self.seed,
                         max_evaluations=self.max_evaluations, max_proposals=self.max_proposals,
                         minibatch_size=self.minibatch_size,
                         require_full_coverage=self.require_full_coverage,
                         objective="official score + 0.001/(1+tokens/1000) only when score==1")
            result = optimize(
                seed_candidate={"bundle": canonical(parent.to_dict())},
                trainset=list(self.training_ids), valset=list(self.selection_ids), adapter=self,
                max_metric_calls=self.max_evaluations,
                **(dict(batch_sampler=_CoverageSampler(self.minibatch_size, self.seed))
                   if self.require_full_coverage else dict(reflection_minibatch_size=self.minibatch_size)),
                skip_perfect_score=False, seed=self.seed, raise_on_exception=True,
                stop_callbacks=lambda _: self._fatal is not None or len(self._usages) >= self.max_proposals
                    or len(self._trials)
                    + 2*self.minibatch_size + len(self.selection_ids) > self.max_evaluations,
                run_dir=str(self.out / "engine") if self.out else None,
                cache_evaluation=False, use_merge=False,
            )
            selected = _decode(result.best_candidate)
            if self._fatal:
                raise RuntimeError(self._fatal)
            if self.require_full_coverage and not set(self.training_ids+self.selection_ids) <= {
                    trial.task_id for trial in self._trials if trial.valid}:
                raise RuntimeError("incomplete_training_coverage")
            if self.require_full_coverage and not set(self.training_ids) <= self._reflected:
                raise RuntimeError("incomplete_reflection_coverage")
            self._record("selected", bundle_id=selected.identity, candidate=selected.to_dict(),
                         candidates=result.num_candidates, scores=result.val_aggregate_scores)
            self.receipt = self._snapshot(selected.identity)
            usage = _sum_usage(self._usages)
            self._record("complete", usage=asdict(usage), search=asdict(self.receipt))
        except Exception as exc:
            self.receipt = self._snapshot(selected.identity)
            error = SearchError(self._fatal or type(exc).__name__, _sum_usage(self._usages), self.receipt)
            try:
                self._record("failed", error=str(error), usage=asdict(error.usage), search=asdict(self.receipt))
            except Exception:
                pass  # The caller still receives all usage if this sink is unavailable.
            raise error from None
        return Proposal(selected.to_dict(), self._hypotheses.get(selected.identity,
                        "GEPA retained the original bundle; no searched improvement was selected."),
                        usage, search=self.receipt)

    def evaluate(self, batch, candidate, capture_traces=False):
        from gepa.core.adapter import EvaluationBatch
        if self._fatal:
            raise RuntimeError(self._fatal)
        if (len(self._trials) + len(batch) > self.max_evaluations
                or any(t not in self.training_ids + self.selection_ids for t in batch)):
            raise ValueError("Search evaluation outside admitted IDs or allowance")
        bundle = _decode(candidate)  # Invalid candidates cannot reach a GUI callback.
        outputs, scores, traces = [], [], []
        for task_id in batch:
            split = "search_train" if task_id in self.training_ids else "search_selection"
            try:
                trial, trace = self.evaluator(task_id, bundle, split)
            except Exception as exc:
                usage = getattr(exc, "usage", None)
                trial = Evaluation(task_id, bundle.identity, None,
                    usage if isinstance(usage, Usage) else Usage(None, None), "error", type(exc).__name__)
                trace = {}
            if not isinstance(trial, Evaluation) or not isinstance(trial.usage, Usage):
                trial = Evaluation(task_id, bundle.identity, None, Usage(None, None),
                                   "error", "invalid_evaluation_receipt")
            elif trial.task_id != task_id or trial.bundle_id != bundle.identity:
                trial = Evaluation(task_id, bundle.identity, None, trial.usage, "error", "identity_mismatch")
            self._trials.append(trial)
            self._record("evaluation", split=split, trial=asdict(trial))
            if not trial.valid:
                self._fatal = "invalid_or_unknown_evaluation"
                raise RuntimeError(self._fatal)
            try:
                if not isinstance(trace, dict):
                    raise ValueError("Expected a JSON trace")
                trace = json.loads(canonical(trace))
            except (ValueError, TypeError):
                self._fatal = "invalid_trace"
                raise RuntimeError(self._fatal)
            self._record("trace", task_id=task_id, bundle_id=bundle.identity, split=split, trace=trace)
            outputs.append(asdict(trial))
            scores.append(trial.score + (.001/(1+trial.usage.tokens/1000) if trial.score == 1 else 0))
            traces.append(dict(task_id=task_id, trace=trace))
        return EvaluationBatch(outputs, scores, traces if capture_traces else None)

    def make_reflective_dataset(self, candidate, eval_batch, components_to_update):
        if components_to_update != ["bundle"]:
            self._fatal = "unknown_component"
            return {"bundle": []}
        evidence = []
        for trace, output in zip(eval_batch.trajectories or [], eval_batch.outputs):
            task_id = trace["task_id"]
            if task_id not in self.training_ids:
                self._fatal = "selection_trace_in_reflection"
                return {"bundle": []}
            initial = self._initial[task_id]
            evidence.append(asdict(Feedback(task_id, dict(initial=initial.trace,
                current=trace["trace"], evaluation=output), initial.attribution)))
        return {"bundle": evidence}

    def propose_new_texts(self, candidate, reflective_dataset, components_to_update):
        # GEPA retries proposer exceptions internally. Latch faults and return no
        # mutation, so no exception can trigger another paid model request.
        if self._fatal:
            return {}
        try:
            return self._propose(candidate, reflective_dataset, components_to_update)
        except Exception as exc:
            self._fatal = "reflection_adapter_" + type(exc).__name__
            return {}

    def _propose(self, candidate, reflective_dataset, components_to_update):
        try:
            state = dict(parent=_decode(candidate).to_dict(), training=reflective_dataset["bundle"])
            self._reflected.update(item['task_id'] for item in state['training'])
            proposal = self.propose(json.loads(canonical(state)))
        except Exception as exc:
            usage = getattr(exc, "usage", None)
            self._usages.append(usage if isinstance(usage, Usage) else Usage(None, None))
            self._fatal = "reflection_" + type(exc).__name__
            return {}
        if not isinstance(proposal, Proposal) or not isinstance(proposal.usage, Usage):
            self._usages.append(Usage(None, None))
            self._fatal = "invalid_proposal_receipt"
            return {}
        self._usages.append(proposal.usage)
        if not proposal.usage.known:
            self._fatal = "unknown_reflection_usage"
            return {}
        try:
            bundle = Bundle.from_dict(proposal.candidate)
            validate_dependencies(bundle)
            if type(proposal.hypothesis) is not str or not proposal.hypothesis.strip():
                raise ValueError("Missing hypothesis")
        except (ValueError, TypeError, KeyError):
            self._record("rejected_schema", usage=asdict(proposal.usage), candidate=proposal.candidate)
            return {}
        self._hypotheses[bundle.identity] = proposal.hypothesis
        self._record("proposal", bundle_id=bundle.identity, candidate=bundle.to_dict(),
                     hypothesis=proposal.hypothesis, usage=asdict(proposal.usage))
        text = canonical(bundle.to_dict())
        return {"bundle": text} if text != candidate["bundle"] else {}
