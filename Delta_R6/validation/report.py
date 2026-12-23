"""Summarize frozen R6 validation rows without imputing absent official scores."""
import json
import sys
from collections import Counter


DOMAINS = ("appworld", "swegym")
STATUSES = ("scored", "pending", "error", "missing")
SOURCES = ("fresh", "reuse_native", "reuse_contrast", "missing")


def _ratio(x, n):
    return x / n if n else None


def _validate(rows):
    seen = set()
    for r in rows:
        task = r["task"]
        key = (r["domain"], task)
        if not task or key in seen or r["domain"] not in DOMAINS:
            raise ValueError(f"invalid or duplicate validation task {key!r}")
        seen.add(key)
        if r["status"] not in STATUSES or r["source"] not in SOURCES:
            raise ValueError(f"invalid status or source for {task}")
        for k in ("physical", "requested"):
            if type(r.get(k, 0)) is not int or r.get(k, 0) < 0:
                raise ValueError(f"invalid {k} for {task}")
        if r["status"] != "scored":
            continue
        if r["source"] == "missing" or r["action"] not in ("native", "contrast"):
            raise ValueError(f"invalid scored action for {task}")
        for arm in ("native", "candidate"):
            a = r.get(arm) or {}
            if (a.get("score") not in (0, 1) or type(a.get("tokens")) is not int
                    or a["tokens"] < 0):
                raise ValueError(f"missing {arm} result for {task}")
        if r["source"] == "reuse_native":
            if (r["action"] != "native" or r.get("requested") or
                    any(r["native"][k] != r["candidate"][k] for k in ("score", "tokens"))):
                raise ValueError(f"same-arm mismatch for {task}")
        if r["source"] == "reuse_contrast" and (r["action"] != "contrast" or r.get("requested")):
            raise ValueError(f"inconsistent historical contrast for {task}")


def _tokens(rows):
    native = sum(r["native"]["tokens"] for r in rows)
    candidate = sum(r["candidate"]["tokens"] for r in rows)
    return dict(n=len(rows), native=native, candidate=candidate, saved=native - candidate,
                saved_fraction=_ratio(native - candidate, native))


def _pairs(rows):
    n = len(rows)
    native = sum(r["native"]["score"] for r in rows)
    candidate = sum(r["candidate"]["score"] for r in rows)
    joint = [r for r in rows if r["native"]["score"] and r["candidate"]["score"]]
    return dict(n=n, native_pass=native, candidate_pass=candidate,
                native_rate=_ratio(native, n), candidate_rate=_ratio(candidate, n),
                rate_difference=_ratio(candidate - native, n),
                wins=candidate - len(joint), losses=native - len(joint),
                both_pass=len(joint), both_fail=n - native - candidate + len(joint),
                tokens=_tokens(rows), common_pass_tokens=_tokens(joint),
                physical=sum(r.get("physical", 0) for r in rows))


def _summary(rows):
    scored = [r for r in rows if r["status"] == "scored"]
    statuses = Counter(r["status"] for r in rows)
    sources = Counter(r["source"] for r in rows)
    return dict(
        tasks=len(rows), statuses={k: statuses[k] for k in STATUSES},
        sources={k: sources[k] for k in SOURCES},
        coverage=_ratio(len(scored), len(rows)),
        physical=sum(r.get("physical", 0) for r in rows),
        review_enabled=sum(bool(r.get("review")) for r in rows),
        review_requested=sum(r.get("requested", 0) for r in rows),
        unscored=[dict(task=r["task"], status=r["status"], source=r["source"],
                       reason=r.get("reason"), physical=r.get("physical", 0))
                  for r in rows if r["status"] != "scored"],
        paired=_pairs(scored),
        fresh=_pairs([r for r in scored if r["source"] == "fresh"]),
        reuse_native=_pairs([r for r in scored if r["source"] == "reuse_native"]),
        reuse_contrast=_pairs([r for r in scored if r["source"] == "reuse_contrast"]),
        changed_posthoc=_pairs([r for r in scored if r["action"] != "native"
                               or r.get("requested", 0) > 0]),
    )


def report(rows):
    """'changed_posthoc' overlaps source groups and cannot define the main effect."""
    rows = list(rows)
    _validate(rows)
    return dict(
        protocol="Frozen validation. Logical tokens include the common prefix per arm. "
                 "Physical counts include newly incurred tokens on unscored tasks. "
                 "Fresh compares new branches to historical controls. "
                 "changed_posthoc is an overlapping diagnostic subset.",
        summary=_summary(rows),
        domains={d: _summary([r for r in rows if r["domain"] == d]) for d in DOMAINS},
    )


if __name__ == "__main__":
    if len(sys.argv) == 2:
        with open(sys.argv[1], encoding="utf-8-sig") as f:
            data = json.load(f)
    else:
        data = json.load(sys.stdin)
    print(json.dumps(report(data["rows"] if isinstance(data, dict) else data),
                     ensure_ascii=False, indent=2, allow_nan=False))
