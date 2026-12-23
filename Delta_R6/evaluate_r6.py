"""Training-only, leave-one-scenario/repository-out replay of R6 against native.

The recorded intervention pairs are incomplete. Report exact matches only,
without imputing the missing third action or treating a fallback as a trial.
"""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

if __package__:
    from .learn_r6 import fit, predict
else:
    from learn_r6 import fit, predict


def _outcomes(row):
    observed = {}
    for arm in ("parent", "child"):
        result = row[arm]
        action = result["policy"][row["state"]]
        if action in observed or action not in ("native", "contrast", "deepen"):
            raise ValueError(f"invalid intervention pair for {row['task']}")
        score, tokens = result["score"], result["tokens"]
        if score not in (0, 1) or type(tokens) is not int or tokens <= 0:
            raise ValueError(f"invalid score or token count for {row['task']}")
        observed[action] = dict(arm=arm, score=int(score), tokens=tokens)
    return observed


def _replay(policy, row):
    context = row.get("context")
    action = predict(policy, row["domain"], row["state"], context)
    observed = _outcomes(row)
    missing = sorted({"native", action} - observed.keys())
    status = "abstain" if action == "native" else "unsupported" if missing else "supported"
    return dict(task=row["task"], domain=row["domain"], group=row["group"],
                state=row["state"], context=context, action=action,
                status=status, missing=missing, observed=observed)


def _ratio(a, b):
    return a / b if b else None


def _token_stats(pairs):
    native = sum(a["tokens"] for a, _ in pairs)
    policy = sum(b["tokens"] for _, b in pairs)
    return dict(n=len(pairs), native=native, policy=policy, saved=native - policy,
                saved_fraction=_ratio(native - policy, native))


def _summary(tasks):
    counts = Counter(t["status"] for t in tasks)
    pairs = [(t["observed"]["native"], t["observed"][t["action"]])
             for t in tasks if t["status"] == "supported"]
    n = len(pairs)
    proposed = n + counts["unsupported"]
    native = sum(a["score"] for a, _ in pairs)
    policy = sum(b["score"] for _, b in pairs)
    joint = [(a, b) for a, b in pairs if a["score"] and b["score"]]
    return dict(
        tasks=len(tasks), abstain=counts["abstain"], proposed=proposed,
        unsupported=counts["unsupported"], supported=n,
        actions=dict(Counter(t["action"] for t in tasks)),
        missing_native=sum("native" in t["missing"] for t in tasks),
        missing_intervention=sum(t["action"] != "native" and t["action"] in t["missing"]
                                 for t in tasks),
        intervention_rate=_ratio(proposed, len(tasks)), coverage=_ratio(n, len(tasks)),
        support_given_intervention=_ratio(n, proposed),
        paired=dict(n=n, native_pass=native, policy_pass=policy,
                    native_rate=_ratio(native, n), policy_rate=_ratio(policy, n),
                    wins=policy - len(joint), losses=native - len(joint),
                    tokens=_token_stats(pairs), common_pass_tokens=_token_stats(joint))
        if pairs else None,
    )


def evaluate(rows):
    """Hold out all tasks of one group at once. Fit only on its domain peers."""
    by_domain = defaultdict(lambda: defaultdict(list))
    seen = set()
    for row in rows:
        if row.get("split") != "train" or row.get("status") != "matched":
            raise ValueError("R6 replay requires matched training outcomes only")
        task, domain, group = row["task"], row["domain"], row["group"]
        if not task or (domain, task) in seen:
            raise ValueError(f"missing or duplicate task {task!r}")
        if (not isinstance(group, str) or not group.strip() or
                domain not in ("swegym", "appworld") or row["state"] not in ("solo", "rival")):
            raise ValueError(f"invalid domain, state or group for {task}")
        seen.add((domain, task))
        by_domain[domain][group].append(row)

    tasks, groups, domains = [], [], {}
    for domain, buckets in sorted(by_domain.items()):
        domain_tasks = []
        for group in sorted(buckets):
            train = [r for g, rs in buckets.items() if g != group for r in rs]
            policy = fit(train)
            fold = [_replay(policy, r) for r in sorted(buckets[group], key=lambda x: x["task"])]
            groups.append(dict(domain=domain, group=group, train_tasks=len(train),
                               train_groups=len(buckets) - 1, rules=policy["rules"],
                               summary=_summary(fold)))
            domain_tasks.extend(fold)
        domains[domain] = _summary(domain_tasks)
        tasks.extend(domain_tasks)
    return dict(protocol="train_only_leave_one_group_out", anchor="native",
                scope="Paired metrics cover supported interventions only. Tokens include prefix.",
                summary=_summary(tasks), domains=domains, groups=groups, tasks=tasks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON rows, an object with rows, or JSONL")
    parser.add_argument("-o", "--output", type=Path)
    args = parser.parse_args()
    raw = args.input.read_text(encoding="utf-8-sig")
    try:
        rows = json.loads(raw)
    except json.JSONDecodeError:
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    if isinstance(rows, dict):
        rows = rows.get("rows", [rows])
    report = json.dumps(evaluate(rows), indent=2, ensure_ascii=False, allow_nan=False)
    if args.output:
        if args.output.resolve() == args.input.resolve():
            parser.error("output must differ from the input")
        args.output.write_text(report + "\n", encoding="utf-8")
    else:
        print(report)


if __name__ == "__main__":
    main()
