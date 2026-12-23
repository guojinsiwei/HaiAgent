"""R7 training-only action selection on paired forks.

The intervention is the registered action *and* its optional preferences.
Never infer an axis or a route preference from a post-fork planner response.
All decisions sharing an anchor must use the same observed continue arm.
"""
from collections import Counter, defaultdict
import re
from statistics import median


FEATURES = {
    "memory": ("applicable", "recheck", "none"),
    "rival": ("ready", "deferred", "none"),
    "progress": ("blocked", "advancing", "unknown"),
}
PREFERENCES = {
    "axis": ("hypothesis", "mechanism", "target"),
    "memory": ("apply", "recheck", "auto"),
    "route": ("stay", "reconsider", "auto"),
}
MIN_GROUPS = 3
MIN_SAVING = 0.05
CONTINUE = ("continue", ())


def _require(test, message):
    if not test:
        raise ValueError(message)


def _context(features):
    if isinstance(features, dict) and all(features.get(k) in values for k, values in FEATURES.items()):
        return tuple((k, features[k]) for k in FEATURES)
    return None


def _option(arm, features):
    action = arm.get("action")
    _require(action in ("contrast", "deepen", "continue"), "invalid action")
    prefs = arm.get("preference", {})
    _require(isinstance(prefs, dict) and prefs.keys() <= PREFERENCES.keys(), "unknown preference")
    selected = {}
    for k, values in PREFERENCES.items():
        value = arm.get(k, prefs.get(k))
        if k not in arm and k not in prefs:
            continue
        _require(value in values and prefs.get(k, value) == value, "invalid or conflicting preference")
        if value != "auto":
            selected[k] = value
    _require(not selected or action == "contrast", "preference outside contrast")
    if "memory" in selected:
        _require(features["memory"] != "none" and
                 (selected["memory"] != "apply" or features["memory"] == "applicable"),
                 "unavailable experience")
    if selected.get("route") == "reconsider":
        _require(features["rival"] != "none", "no competing route")
    return action, tuple(selected.items())


def _decision(option):
    return {"action": option[0], "preference": dict(option[1])}


def choose(model, domain, features):
    """Match only known pre-fork state. Never generalize an absent memory or rival."""
    state = _context(features)
    if state and domain in ("appworld", "swegym"):
        for r in model["rules"]:
            if r["domain"] == domain and r["when"] == dict(state):
                return _decision(_option(r, features))
    return _decision(CONTINUE)


def _index(pairs, exclude=None):
    """Index one decision point per task, with one or more registered contrasts."""
    forks = {}
    identities = {}
    for row in pairs:
        _require(isinstance(row, dict) and row.get("split") == "train", "training split required")
        task, group, domain, anchor = (row.get(k) for k in ("task", "group", "domain", "anchor"))
        _require(domain in ("appworld", "swegym") and all(
            isinstance(s, str) and s.strip() and s == s.strip() for s in (task, group)),
            "invalid task, domain or group")
        _require(isinstance(anchor, str) and re.fullmatch("[0-9a-f]{64}", anchor), "invalid anchor")
        key = domain, task
        _require(identities.setdefault(key, (group, anchor)) == (group, anchor),
                 "task reused with a different group or anchor")
        if group == exclude:
            continue
        features = row.get("features")
        state = _context(features)
        _require(state and row.get("status", "matched") in ("matched", "scored"), "unmatched fork")
        a, b = row.get("control"), row.get("candidate")
        for arm in (a, b):
            _require(isinstance(arm, dict) and arm.get("executed") is True and
                     arm.get("status", "scored") in ("matched", "scored"), "incomplete arm")
            _require(type(arm.get("tokens")) is int and arm["tokens"] > 0 and
                     type(arm.get("score")) in (int, float) and arm["score"] in (0, 1),
                     "invalid score or tokens")
            for k in ("anchor", "features", "task", "group", "domain", "split"):
                _require(arm.get(k, row[k]) == row[k], "inconsistent fork " + k)
        for k in ("environment", "model", "config", "budget", "prefix"):
            _require(a.get(k, row.get(k)) == b.get(k, row.get(k)) and
                     (k not in row or a.get(k, row[k]) == row[k]), "inconsistent " + k)
        option = _option(b, features)
        _require(_option(a, features) == CONTINUE and option != CONTINUE, "unpaired action")
        control = (a["score"], a["tokens"])
        _, previous, arms = forks.setdefault(key, (group, state, {CONTINUE: control}))
        _require(previous == state and arms[CONTINUE] == control, "conflicting shared control")
        _require(option not in arms, "duplicate intervention")
        arms[option] = (b["score"], b["tokens"])
    return forks


def _stats(rows):
    wins, losses, joint = set(), 0, defaultdict(list)
    saved = base = other = 0
    for group, (a, n), (b, m) in rows:
        saved += n - m
        if b > a:
            wins.add(group)
        elif b < a:
            losses += 1
        elif a == 1:
            joint[group].append((n - m) / n)
            base += n
            other += m
    return dict(pairs=len(rows), groups=len({r[0] for r in rows}), win_groups=len(wins),
                wins=sum(b[0] > a[0] for _, a, b in rows), losses=losses,
                common=sum(map(len, joint.values())), common_groups=len(joint),
                common_saving=(base - other) / base if base else None, saved=saved,
                group_median=median(median(v) for v in joint.values()) if joint else None)


def _assess(cases, option, reference=CONTINUE):
    """Direct common support only. Accuracy dominates savings on jointly solved tasks."""
    rows = [(group, arms[reference], arms[option]) for group, arms in cases
            if option in arms and reference in arms]
    stats = _stats(rows)
    if stats["losses"]:
        return "regression", stats
    if stats["groups"] < MIN_GROUPS:
        return "insufficient_groups", stats
    if stats["wins"]:
        return ("success" if stats["win_groups"] >= 2 else "single_winning_group"), stats
    if stats["common_groups"] < MIN_GROUPS:
        return "insufficient_common_passes", stats

    def efficient(s):
        return (s["saved"] >= 0 and s["common_saving"] >= MIN_SAVING and
                s["group_median"] >= MIN_SAVING)

    if not efficient(stats):
        return "insufficient_savings", stats
    for group in {row[0] for row in rows}:
        if not efficient(_stats([row for row in rows if row[0] != group])):
            return "unstable_savings", stats
    return "efficiency", stats


def _fit(forks):
    cells = defaultdict(list)
    for (domain, _), (group, state, arms) in forks.items():
        cells[domain, state].append((group, arms))
    rules, candidates = [], []
    for (domain, state), cases in sorted(cells.items()):
        supported = []
        for option in sorted({k for _, arms in cases for k in arms if k != CONTINUE}):
            result, stats = _assess(cases, option)
            rule = dict(domain=domain, when=dict(state), **_decision(option))
            candidates.append(dict(**rule, result=result, stats=stats))
            if result in ("success", "efficiency"):
                supported.append((option, rule))
        # If several interventions succeeded on different tasks, their pooled
        # deltas cannot resolve which one is better. Require a direct comparison.
        for option, rule in supported:
            if all(_assess(cases, option, other)[0] in ("success", "efficiency")
                   for other, _ in supported if option != other):
                rules.append(rule)
                break
    return dict(rules=rules, audit=dict(tasks=len(forks), candidates=candidates,
                                       min_groups=MIN_GROUPS, min_saving=MIN_SAVING))


def fit(pairs, exclude=None):
    """Rebuild a frozen decision table without the excluded repository or scenario."""
    return _fit(_index(pairs, exclude))


def replay(pairs):
    """Leave out an entire group. Report each fixed baseline on observed overlap only."""
    forks = _index(pairs)
    counts = Counter()
    comparisons = defaultdict(list)
    for held in sorted({v[0] for v in forks.values()}):
        policy = _fit({k: v for k, v in forks.items() if v[0] != held})
        for (domain, _), (group, state, arms) in forks.items():
            if group != held:
                continue
            choice = _option(choose(policy, domain, dict(state)), dict(state))
            counts["tasks"] += 1
            counts["proposed"] += int(choice != CONTINUE)
            if choice not in arms:
                counts["unsupported"] += 1
                continue
            for fixed, outcome in arms.items():
                comparisons[domain, fixed].append((group, outcome, arms[choice]))
    return dict(tasks=counts["tasks"], proposed=counts["proposed"], unsupported=counts["unsupported"],
                comparisons=[dict(domain=d, fixed=_decision(k), stats=_stats(v))
                             for (d, k), v in sorted(comparisons.items())])
