"""Predeclared engineering gates; these margins are not significance tests.

Development may be reused during search. Confirmation is consumed once by a
single final candidate and can only publish that candidate or the initial policy.
"""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import math


RULE = {
    'version': 'paired-official-score-v2',
    'max_token_ratio': 1.15,
    'min_success_gain': 2,
    'min_token_reduction': 0.10,
    'interpretation': 'Predeclared engineering margins, not statistical significance',
}
POLICY_FAILURES = frozenset({'local_limit'})
ENGINEERING_FAILURES = frozenset({'model_error', 'execution_error', 'setup_error', 'cleanup_error'})


def validate_design(plan, known_tasks, allowed_arms):
    target = plan.get('training_target', 72)
    if type(target) is not int or target < 1:
        raise ValueError('Positive training_target required')
    groups = {}
    for name, size in (('train', target), ('validation', 36), ('test', 66),
                       ('development', 18), ('confirmation', 18)):
        values = plan[name]
        if len(values) != size or len(set(values)) != size:
            raise ValueError(f'{name}: expected {size} unique tasks')
        groups[name] = set(values)
    primary = [groups[name] for name in ('train', 'validation', 'test')]
    if any(a & b for i, a in enumerate(primary) for b in primary[i + 1:]):
        raise ValueError('Training, validation and test must be disjoint')
    if set.union(*primary) - set(known_tasks):
        raise ValueError('Unknown benchmark task')
    if (groups['development'] & groups['confirmation'] or
            groups['development'] | groups['confirmation'] != groups['validation']):
        raise ValueError('Validation must be exactly disjoint development and confirmation')
    if [t for r in plan['rounds'] for t in r['train']] != plan['train']:
        raise ValueError('Training rounds must cover each planned task exactly once')
    for row in plan['rounds']:
        if not 1 <= len(row['train']) <= 8 or row['validation'] != plan['development']:
            raise ValueError('Rounds require 1..8 training tasks and the fixed development set')
    arms = set(plan['initial'])
    if not arms or not arms <= set(allowed_arms):
        raise ValueError('Unexpected or empty method arms')
    slots = plan['task_concurrency']
    if type(slots) is not int or not 1 <= slots <= 15:
        raise ValueError('task_concurrency must be between 1 and 15')


def assess(parent_id, child_id, old, new, forbidden_ids, expected_ids, stage):
    if stage not in {'development', 'confirmation'}:
        raise ValueError('Unknown selection stage')
    expected = set(expected_ids)
    if not expected or len(expected) != len(expected_ids) or expected & set(forbidden_ids):
        raise ValueError('Invalid or contaminated selection task set')

    def index(rows, identity):
        output = {}
        for row in rows:
            if (row['split'] != 'validation' or row['policy_id'] != identity or
                    row['task_id'] in output):
                raise ValueError('Invalid paired trial identity')
            score, tokens = row['score'], row['tokens']
            if (type(score) not in (int, float) or not math.isfinite(score) or
                    not 0 <= score <= 1 or type(tokens) is not int or tokens < 0):
                raise ValueError('Complete official score and known usage required')
            if not isinstance(row.get('episode_status'), str) or not row['episode_status']:
                raise ValueError('Episode status required for stability gate')
            output[row['task_id']] = row
        if set(output) != expected:
            raise ValueError('Complete frozen paired task set required')
        return output

    a, b = index(old, parent_id), index(new, child_id)
    if any(a[k]['comparison_key'] != b[k]['comparison_key'] for k in expected):
        raise ValueError('Paired execution conditions differ')
    scores = [sum(r['score'] for r in rows.values()) for rows in (a, b)]
    full = [sum(r['score'] == 1 for r in rows.values()) for rows in (a, b)]
    tokens = [sum(r['tokens'] for r in rows.values()) for rows in (a, b)]
    ratio = tokens[1] / tokens[0] if tokens[0] else (1.0 if not tokens[1] else None)
    failures = [sorted(k for k, r in rows.items()
                       if r['episode_status'] in POLICY_FAILURES) for rows in (a, b)]
    engineering = [sorted(k for k, r in rows.items()
                          if r['episode_status'] in ENGINEERING_FAILURES) for rows in (a, b)]
    warnings = [sorted(k for k, r in rows.items() if r['episode_status'] == 'protocol_error')
                for rows in (a, b)]
    quality = scores[1] >= scores[0] and full[1] >= full[0]
    improvement = full[1] - full[0] >= RULE['min_success_gain']
    saving = tokens[0] > 0 and tokens[1] <= tokens[0] * (1 - RULE['min_token_reduction'])
    if parent_id == child_id:
        reason = 'unchanged_candidate'
    elif any(engineering):
        reason = 'engineering_failure'
    elif failures[1]:
        reason = 'candidate_policy_failure'
    elif not quality:
        reason = 'quality_regression'
    elif ratio is None or ratio > RULE['max_token_ratio']:
        reason = 'token_ratio_exceeded'
    elif not (improvement or saving):
        reason = 'insufficient_margin'
    else:
        reason = 'success_gain' if improvement else 'token_saving'
    return dict(approved=reason in {'success_gain', 'token_saving'}, reason=reason,
                stage=stage, parent_id=parent_id, candidate_id=child_id,
                scores=scores, full_successes=full, tokens=tokens, token_ratio=ratio,
                gained_tasks=sorted(k for k in expected if a[k]['score'] != 1 and b[k]['score'] == 1),
                lost_tasks=sorted(k for k in expected if a[k]['score'] == 1 and b[k]['score'] != 1),
                protocol_failures=warnings, policy_failures=failures, engineering_failures=engineering,
                task_ids=list(expected_ids), rule=dict(RULE))


def bounded_batch(jobs, slots, execute, progress):
    """Stop dispatch on the first engineering error; drain in-flight attempts."""
    valid, errors = {}, {}
    cursor = 0
    with ThreadPoolExecutor(max_workers=slots) as pool:
        pending = {}
        while pending or (cursor < len(jobs) and not errors):
            while not errors and cursor < len(jobs) and len(pending) < slots:
                job = jobs[cursor]
                pending[pool.submit(execute, job)] = job
                cursor += 1
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                job = pending.pop(future)
                try:
                    valid[job['out']] = future.result()
                except Exception as exc:
                    errors[job['out']] = f'{type(exc).__name__}: {exc}'
            progress(dict(expected=len(jobs), finished=len(valid) + len(errors),
                          valid=len(valid), errors=dict(errors),
                          in_flight=[j['out'] for j in pending.values()],
                          deferred=[j['out'] for j in jobs[cursor:]], halted=bool(errors)))
    deferred = [j['out'] for j in jobs[cursor:]]
    for out in deferred:
        errors[out] = 'not_started_after_engineering_failure'
    return valid, errors
