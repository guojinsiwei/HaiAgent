"""Learn bounded first-route interventions from paired, training-only forks.

Each candidate is a single pre-fork feature value. Hold an entire scenario or
repository out at a time to check sensitivity. These checks are in-sample
selection diagnostics. Separate held-out runs are needed to measure efficacy.
"""
from collections import Counter, defaultdict
from statistics import median


FEATURES = {
    "uncertainty": ("few", "several", "many"),
    "coverage": ("all", "subset"),
    "lookup": ("targeted", "broad"),
    "unknowns": ("none", "one", "many"),
    "steps": ("short", "long"),
    "grounding": ("none", "one", "many"),
    "confidence": ("low", "high"),
    "inspection": ("direct", "search", "mixed"),
    "quality": ("complete", "partial"),
}
ACTIONS = ("contrast", "deepen")
MIN_GROUPS = 4
MIN_COMMON_SAVING = 0.05


def predict(policy, domain, state, context):
    """Use only declared pre-fork observations. Missing observations abstain."""
    if not isinstance(context, dict):
        return "native"
    for rule in policy["rules"]:
        when = rule["when"]
        if (rule["domain"] == domain and rule["state"] == state and
                rule["action"] in ACTIONS and len(when) == 1 and
                all(v in FEATURES.get(k, ()) and context.get(k) == v
                    for k, v in when.items())):
            return rule["action"]
    return "native"


def _stats(pairs):
    wins, losses, common = 0, 0, 0
    win_groups = set()
    common_by_group = defaultdict(list)
    base_tokens = action_tokens = common_base = common_action = 0
    for group, base, arm in pairs:
        a, b = base["tokens"], arm["tokens"]
        base_tokens += a
        action_tokens += b
        if arm["score"] > base["score"]:
            wins += 1
            win_groups.add(group)
        elif arm["score"] < base["score"]:
            losses += 1
        elif arm["score"]:
            common += 1
            common_base += a
            common_action += b
            common_by_group[group].append((a - b) / a)
    return dict(n=len(pairs), groups=len({p[0] for p in pairs}),
                wins=wins, losses=losses, win_groups=len(win_groups),
                common=common, common_groups=len(common_by_group),
                native_tokens=base_tokens, action_tokens=action_tokens,
                token_savings=base_tokens - action_tokens,
                common_native_tokens=common_base, common_action_tokens=common_action,
                common_saving=(common_base - common_action) / common_base if common else 0.,
                group_median=median(median(v) for v in common_by_group.values()) if common else 0.)


def _efficient(stats):
    return (stats["common_groups"] >= MIN_GROUPS - 1 and
            stats["common_saving"] >= MIN_COMMON_SAVING and
            stats["group_median"] >= MIN_COMMON_SAVING and stats["token_savings"] >= 0)


def _assess(pairs):
    stats = _stats(pairs)
    report = dict(stats=stats, folds=[], criterion=None)
    if stats["groups"] < MIN_GROUPS:
        report["reason"] = "insufficient_groups"
    elif stats["losses"]:
        report["reason"] = "observed_regression"
    elif stats["wins"] and stats["win_groups"] < 2:
        report["reason"] = "single_winning_group"
    elif not stats["wins"] and (stats["common_groups"] < MIN_GROUPS or not _efficient(stats)):
        report["reason"] = "insufficient_common_savings"
    else:
        criterion = "success" if stats["wins"] else "efficiency"
        for held in sorted({p[0] for p in pairs}):
            fold = _stats([p for p in pairs if p[0] != held])
            ok = fold["wins"] > 0 if criterion == "success" else _efficient(fold)
            report["folds"].append(dict(held_out=held, ok=ok, **fold))
        if all(f["ok"] for f in report["folds"]):
            report["criterion"] = criterion
        else:
            report["reason"] = "unstable_after_group_removal"
    return report


def fit(rows):
    """Rebuild from native each time. Never feed a holdout to this function."""
    cells = defaultdict(list)
    seen = set()
    skipped = Counter()
    direction = Counter()
    for row in rows:
        if row.get("split") != "train":
            raise ValueError("non-training row reached optimizer")
        if row.get("status") != "matched":
            skipped["not_matched"] += 1
            continue
        domain, state, group = row["domain"], row["state"], row["group"]
        task = (domain, row["task"])
        if task in seen:
            raise ValueError("duplicate training task")
        seen.add(task)
        if (domain not in ("appworld", "swegym") or state not in ("solo", "rival") or
                not isinstance(group, str) or not group.strip() or not task[1]):
            raise ValueError("invalid fork metadata")
        a, b = row["parent"], row["child"]
        if a.get("environment") != b.get("environment") or any(
                branch.get("state", state) != state or
                branch.get("context", row.get("context")) != row.get("context")
                for branch in (a, b)):
            raise ValueError("inconsistent paired fork")
        pa, pb = a["policy"][state], b["policy"][state]
        if pa == "native" and pb in ACTIONS:
            base, arm, action, side = a, b, pb, "parent"
        elif pb == "native" and pa in ACTIONS:
            base, arm, action, side = b, a, pa, "child"
        else:
            skipped["no_direct_comparison"] += 1
            continue
        if any(x.get("score") not in (0, 1) or type(x.get("tokens")) is not int or
               x["tokens"] <= 0 for x in (base, arm)):
            raise ValueError("invalid paired score or token count")
        context = row.get("context")
        features = [(key, context[key]) for key, values in FEATURES.items()
                    if isinstance(context, dict) and context.get(key) in values]
        if not features:
            skipped["no_allowed_context"] += 1
            continue
        direction[side] += 1
        for key, value in features:
            cells[domain, state, key, value, action].append((group, base, arm))

    # One rule per domain/state. Prefer gains replicated across groups, then
    # broader support. Sorted iteration breaks exact ties independently of row order.
    candidates, winners = [], {}
    for (domain, state, key, value, action), pairs in sorted(cells.items()):
        rule = dict(domain=domain, state=state, when={key: value}, action=action)
        record = dict(**rule, **_assess(pairs), selected=False)
        candidates.append(record)
        if not record["criterion"]:
            continue
        s = record["stats"]
        rank = (s["win_groups"], s["wins"], s["common_groups"], s["groups"],
                min(f["common_saving"] for f in record["folds"]), s["token_savings"])
        slot = (domain, state)
        if slot not in winners or rank > winners[slot][0]:
            winners[slot] = (rank, rule, record)
    rules = []
    for _, rule, record in winners.values():
        record["selected"] = True
        rules.append(rule)
    audit = dict(matched=len(seen), used=sum(direction.values()), native_side=dict(direction),
                 skipped=dict(skipped), min_groups=MIN_GROUPS,
                 min_common_saving=MIN_COMMON_SAVING, candidates=candidates)
    return dict(version=1, default="native", rules=rules, audit=audit)
