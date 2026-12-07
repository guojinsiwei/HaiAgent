"""Pure paired analysis of a predeclared test set; never selects a candidate."""
from collections import defaultdict
import random

from hld_gui import Evaluation, Usage


def _count(value, name):
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError(name + " must be a nonnegative integer or unknown")
    return value


def _cost(records, planned):
    inputs, outputs, calls, cached = [], [], [], []
    for record, trial in records:
        inputs.append(trial.usage.input_tokens)
        outputs.append(trial.usage.output_tokens)
        calls.append(_count(record.get("api_calls"), "api_calls"))
        cached.append(_count(record.get("cached_input_tokens"), "cached_input_tokens"))
    tokens = [a + b if a is not None and b is not None else None for a, b in zip(inputs, outputs)]
    missing = planned - len(records)
    return dict(
        observed_runs=len(records), missing_runs=missing,
        known_input_tokens=sum(v or 0 for v in inputs),
        known_output_tokens=sum(v or 0 for v in outputs),
        known_tokens=sum(v or 0 for v in inputs + outputs),
        unknown_token_runs=sum(v is None for v in tokens),
        total_tokens=sum(tokens) if not missing and None not in tokens else None,
        known_api_calls=sum(v or 0 for v in calls),
        unknown_api_runs=sum(v is None for v in calls),
        total_api_calls=sum(calls) if not missing and None not in calls else None,
        known_cached_input_tokens=sum(v or 0 for v in cached),
        unknown_cache_runs=sum(v is None for v in cached),
    )


def _quantile(values, probability):
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    left = int(position)
    right = min(left + 1, len(ordered) - 1)
    return ordered[left] + (ordered[right] - ordered[left]) * (position - left)


def paired_report(records, task_ids, groups, *, baseline_id, candidate_id,
                  seed=2302, samples=2000):
    """Report all planned tasks and task-family bootstrap uncertainty.

    Input records contain only final-test attempts. Duplicate attempts are an
    error, including engineering retries: resolving them requires a separately
    declared policy, never selecting the best score here. Validity follows the
    library's Evaluation.valid contract (including known token usage).

    Intervals condition on this fixed model run and the supplied family labels;
    they do not estimate model variance across runs or establish data independence.
    """
    ids = tuple(task_ids)
    if (not ids or any(type(t) is not str or not t for t in ids)
            or len(set(ids)) != len(ids)
            or any(type(groups.get(t)) is not str or not groups[t] for t in ids)):
        raise ValueError("A unique nonempty task list and family for every task are required")
    if any(type(value) is not str or not value for value in (baseline_id, candidate_id)):
        raise ValueError("Both frozen bundle identities are required")
    if type(seed) is not int or type(samples) is not int or samples < 2:
        raise ValueError("Bootstrap requires an integer seed and at least two samples")
    arms = {"baseline_test": baseline_id, "learned_test": candidate_id}
    by_arm = {name: {} for name in arms}
    for record in records:
        try:
            split, raw = record["split"], record["evaluation"]
            trial = Evaluation(**{**raw, "usage": Usage(**raw["usage"])})
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Malformed test receipt") from exc
        if (split not in arms or trial.task_id not in ids
                or trial.bundle_id != arms[split]):
            raise ValueError("Test receipt differs from the frozen task, split or bundle")
        if trial.task_id in by_arm[split]:
            raise ValueError("Duplicate test attempt; refusing post-hoc selection")
        # Validate ancillary accounting even for invalid or unresolved attempts.
        _cost([(record, trial)], 1)
        by_arm[split][trial.task_id] = (record, trial)

    arm_report = {}
    for split, runs in by_arm.items():
        valid = [trial for _, trial in runs.values() if trial.valid]
        successful = sum(trial.score == 1 for trial in valid)
        unresolved = len(ids) - len(valid)
        arm_report[split] = dict(
            bundle_id=arms[split], valid=len(valid), invalid=len(runs) - len(valid),
            missing=len(ids) - len(runs), successes=successful,
            valid_success_rate=successful / len(valid) if valid else None,
            valid_mean_score=sum(t.score for t in valid) / len(valid) if valid else None,
            planned_success_rate_bounds=[successful / len(ids), (successful + unresolved) / len(ids)],
            all_observed_costs=_cost(list(runs.values()), len(ids)),
        )

    complete = [t for t in ids if all(t in runs and runs[t][1].valid for runs in by_arm.values())]
    deltas = {}
    for task in complete:
        a, b = (by_arm[name][task][1] for name in arms)
        deltas[task] = (int(b.score == 1) - int(a.score == 1), b.score - a.score)
    success_delta = sum(v[0] for v in deltas.values()) / len(complete) if complete else None
    score_delta = sum(v[1] for v in deltas.values()) / len(complete) if complete else None
    pairs = dict(
        denominator=len(complete), scope="complete_pairs_only",
        success_rate_delta=success_delta, mean_score_delta=score_delta,
        wins=sum(v[1] > 0 for v in deltas.values()),
        losses=sum(v[1] < 0 for v in deltas.values()),
        ties=sum(v[1] == 0 for v in deltas.values()),
        success_wins=sum(v[0] > 0 for v in deltas.values()),
        success_losses=sum(v[0] < 0 for v in deltas.values()),
        costs={name: _cost([runs[t] for t in complete], len(complete)) for name, runs in by_arm.items()},
    )
    inference = None
    reason = "incomplete_pairs"
    if len(complete) == len(ids):
        clusters = defaultdict(list)
        for task in ids:
            clusters[groups[task]].append(deltas[task])
        reason = "fewer_than_two_task_families"
        if len(clusters) >= 2:
            families = [clusters[key] for key in sorted(clusters)]
            rng = random.Random(seed)
            success_draws, score_draws = [], []
            for _ in range(samples):
                selected = [value for _ in families for value in rng.choice(families)]
                success_draws.append(sum(v[0] for v in selected) / len(selected))
                score_draws.append(sum(v[1] for v in selected) / len(selected))
            inference = dict(method="paired_task_family_cluster_percentile_bootstrap",
                confidence=.95, families=len(families), seed=seed, samples=samples,
                success_rate_delta_ci=[_quantile(success_draws, q) for q in (.025, .975)],
                mean_score_delta_ci=[_quantile(score_draws, q) for q in (.025, .975)])
            reason = None
    return dict(planned=len(ids), complete_pairs=len(complete), unresolved=len(ids) - len(complete),
        families=len({groups[t] for t in ids}), arms=arm_report, paired=pairs,
        inference=inference, inference_unavailable_reason=reason,
        limitations=[
            "Complete-pair metrics describe their stated subset; unresolved tasks remain in the planned denominator.",
            "Known partial costs and engineering-invalid attempts remain in all_observed_costs; they are excluded from paired method costs.",
            "This fixed-seed task-family bootstrap does not estimate model variance across runs or prove holdout independence.",
            "Search, proposal, release-validation and maintenance costs belong to separate ledgers.",
        ])
