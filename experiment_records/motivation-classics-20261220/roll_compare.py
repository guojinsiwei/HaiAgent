"""Offline semantic comparison. Directions are local to a point, never pooled."""
from collections import defaultdict
from itertools import combinations, product
from random import Random
from statistics import mean


ARMS = ("high", "rb", "delta")
REPEATS = 5
OUTCOMES = ("diagnostic", "score")


def _group(rows):
    blocks = defaultdict(lambda: defaultdict(dict))
    for r in rows:
        key = (r["task"], r["point"])
        a, rep, route = r["arm"], r["repeat"], r["route"]
        if a not in ARMS or type(rep) is not int:
            raise ValueError(f"Invalid arm or repeat at {key}")
        if route is not None and (not isinstance(route, str) or not route.strip()):
            raise ValueError("Use None for an absent route")
        if type(r["diagnostic"]) is not bool or type(r["score"]) is not int or r["score"] not in (0, 1):
            raise ValueError(f"Invalid binary outcome at {key}")
        triple = blocks[key][rep]
        if a in triple:
            raise ValueError(f"Duplicate row at {key}, repeat {rep}, arm {a}")
        triple[a] = r
    complete, excluded = [], []
    for (task, point), block in sorted(blocks.items()):
        n = sum(len(t) == len(ARMS) for t in block.values())
        if n == len(block) == REPEATS:
            complete.append((task, [block[i] for i in sorted(block)]))
        else:
            excluded.append(dict(task=task, point=point, complete_repeats=n, repeats=len(block)))
    return complete, excluded


def _different(pairs):
    pairs = list(pairs)
    valid = [a != b for a, b in pairs if a is not None and b is not None]
    return (mean(valid) if valid else None, (len(pairs) - len(valid)) / len(pairs))


def _point(triples):
    """One observation per metric per point, regardless of route coverage."""
    values, routes, within = {}, {}, {}
    for a in ARMS:
        routes[a] = [t[a]["route"] for t in triples]
        within[a], missing = _different(combinations(routes[a], 2))
        v = dict(route_missing=routes[a].count(None) / REPEATS,
                 within=within[a], within_missing=missing)
        for k in OUTCOMES:
            v[k] = mean(t[a][k] for t in triples)
        values["arms", a] = v
    for a, b in combinations(ARMS, 2):
        across, missing = _different(product(routes[a], routes[b]))
        matched, matched_missing = _different(zip(routes[a], routes[b]))
        # The contrast needs both within-arm baselines on the very same point.
        comparable = within[a] is not None and within[b] is not None
        baseline = (within[a] + within[b]) / 2 if comparable else None
        v = dict(across=across, across_missing=missing, matched=matched,
                 matched_missing=matched_missing,
                 across_common=across if comparable else None,
                 within_mean_common=baseline,
                 excess=across - baseline if comparable else None)
        for k in OUTCOMES:
            v[k + "_diff"] = mean(t[a][k] - t[b][k] for t in triples)
        values["pairs", a + "-" + b] = v
    return values


def _quantile(sorted_values, p):
    x = (len(sorted_values) - 1) * p
    i = int(x)
    return sorted_values[i] + (x - i) * (sorted_values[i + 1] - sorted_values[i])


def _estimate(tasks, samples, seed):
    # Blocks and points are sorted so identical task sets use identical draws.
    values = [mean(points) for points in tasks.values()]
    n = len(values)
    ci = None
    if n >= 2:
        rng = Random(seed)
        draws = sorted(sum(rng.choices(values, k=n)) / n for _ in range(samples))
        ci = [_quantile(draws, p) for p in (.025, .975)]
    return dict(estimate=mean(values) if values else None, ci95=ci, tasks=n,
                points=sum(map(len, tasks.values())))


def summarize(rows, *, samples=5000, seed=20261222):
    """Compare fully paired points. Returns JSON-safe rates on the 0–1 scale.

    For each A-B pair, score_diff and diagnostic_diff are A minus B.
    Across compares all 25 cross-arm pairs. Matched restricts to the 5 with
    equal repeat IDs. Within compares the 10 unordered pairs of distinct runs.
    Missing routes are excluded from disagreements but counted separately.
    Excess subtracts the mean of both within rates from across on common points.
    All estimates weight points equally within tasks and tasks equally overall.
    Intervals are descriptive percentile bootstrap intervals over whole tasks,
    omitted when fewer than two eligible tasks contribute to the estimate.
    """
    if type(samples) is not int or samples < 2 or type(seed) is not int:
        raise ValueError("Expected integer samples >= 2 and integer seed")
    blocks, excluded = _group(rows)
    result = dict(points=len(blocks), tasks=len({t for t, _ in blocks}),
                  excluded=excluded, arms={}, pairs={},
                  bootstrap=dict(unit="task", method="percentile", samples=samples, seed=seed))
    by_metric = defaultdict(lambda: defaultdict(list))
    for task, triples in blocks:
        for (section, name), metrics in _point(triples).items():
            for key, value in metrics.items():
                groups = by_metric[section, name, key]
                if value is not None:
                    groups[task].append(value)
    for (section, name, key), tasks in by_metric.items():
        result[section].setdefault(name, {})[key] = _estimate(tasks, samples, seed)
    return result
