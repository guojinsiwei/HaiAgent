"""Read-only JSON snapshot. Full totals include failed attempts, paired totals only scored attempts."""
import argparse
import json
import re
from collections import Counter
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path
from time import time

DEFAULT = Path(__file__).resolve().parent / "fourtemp-20261221"
ARMS = ("fixed", "high", "linear", "delta")


def read(path):
    return json.loads(path.read_bytes()) if path.is_file() else {}


def lines(path):
    if path.is_file():
        with path.open("rb") as stream:
            for line in stream:
                if line.endswith(b"\n") and line.strip():  # ignore a live half-written tail
                    yield json.loads(line)


def brief(error):
    return re.sub(r"(?i)sk-[\w-]+|bearer\s+\S+", "[redacted]", str(error))[:160]


def meter():
    return dict(counts=Counter(), roles=Counter(), temperatures=Counter(), echoes=Counter(),
                requested=Counter(), returned=Counter(), versions=Counter(), snapshots=Counter(),
                fingerprints=Counter(), endpoints=Counter(), peers=Counter(), errors=Counter())


def measure(folder, m):
    # Count a UID once, including a dial failure with no start record.
    path = folder / "physical.jsonl"
    last = {r["uid"]: r for r in lines(path)}
    tokens = 0
    c = m["counts"]
    for r in last.values():
        event = r["event"]
        c["attempts"] += 1
        c["pending" if event == "start" else event] += 1
        c["posted"] += int(bool(r.get("posted", event == "ok")))
        m["requested"][r.get("requested") or "?"] += 1
        m["endpoints"][r.get("endpoint") or "?"] += 1
        m["peers"][(r.get("route") or {}).get("peer") or "?"] += 1
        if event == "start":
            continue
        tokens += r.get("tokens") or 0
        c["unknown"] += int(bool(r.get("unknown")))
        c["reasoning_tokens"] += r.get("reasoning_tokens") or 0
        if event == "error":
            m["errors"][brief(r.get("error"))] += 1
            continue
        c["with_reasoning"] += int(bool(r.get("reasoning_present")))
        c["missing_reasoning_counter"] += int(r.get("reasoning_tokens") is None)
        m["roles"][r.get("role") or "?"] += 1
        for field, name in (("temperature","temperatures"), ("echo","echoes"), ("returned","returned"),
                            ("version","versions"), ("snapshot","snapshots"), ("fingerprint","fingerprints")):
            m[name][str(r[field]) if r.get(field) is not None else "?"] += 1
    c["known_tokens"] += tokens
    return tokens


def compare(scores, arms):
    common = set.intersection(*(set(scores[a]) for a in arms))
    passed = {t for t in common if all(scores[a][t][0] for a in arms)}
    return dict(n=len(common), shared_pass=len(passed), **{
        a:dict(passed=sum(scores[a][t][0] for t in common),
               known_tokens=sum(scores[a][t][1] for t in common),
               shared_pass_tokens=sum(scores[a][t][1] for t in passed)) for a in arms})


def summarize(root, recent=300):
    if not (root / "design.json").is_file():
        raise SystemExit(f"No design.json in {root}")
    design = read(root / "design.json")
    tasks = design["tasks"]
    now = time()
    scores = {a:{} for a in ARMS}
    full, errors, running = {}, [], []
    latest = [0, None]

    def age(d):
        newest = max((f.stat().st_mtime for f in d.iterdir() if f.suffix in (".json", ".jsonl")), default=0)
        if newest > latest[0]:
            latest[:] = [newest, str(d.relative_to(root))]
        return max(0, int(now - newest)) if newest else None

    for a in ARMS:
        m, states = meter(), Counter()
        full[a] = dict(status=states, usage=m)
        for t in tasks:
            state = "waiting"
            for d in sorted((root/"full"/a/t).glob("attempt-*")):
                tokens = measure(d, m)
                tools = sum(r.get("type") == "tool" for r in lines(d/"events.jsonl"))
                m["counts"]["tools"] += tools
                elapsed = age(d)
                grade, failure = read(d/"official.json"), read(d/"failed.json")
                if grade:
                    s = grade.get("score")
                    if (grade.get("task",t) != t or grade.get("arm",a) != a or type(s) != int
                            or s not in (0,1) or grade.get("status","graded") != "graded" or t in scores[a]):
                        raise ValueError(f"Duplicate or inconsistent grade: {d}")
                    scores[a][t] = (s,tokens)
                    state = "scored"
                elif failure:
                    state = "failed"
                    errors.append([a,t,d.name,brief(failure.get("error",failure.get("kind")))])
                elif (d/"solved.json").is_file():
                    state = "awaiting_grade"
                elif (d/"started.json").is_file():
                    state = "solving" if (d/"ready.json").is_file() else "initializing"
                else:
                    state = "waiting"
            if t in scores[a]:
                state = "scored"
            elif state in ("solving", "initializing", "awaiting_grade"):
                running.append(dict(arm=a,task=t,state=state,tools=tools,known_tokens=tokens,
                                    age_s=elapsed,recent=elapsed is not None and elapsed <= recent))
            states[state] += 1
        full[a].update(passed=sum(x[0] for x in scores[a].values()),
                       scored_tokens=sum(x[1] for x in scores[a].values()))

    proposals = dict(expected=len(tasks)*8, done=0, by_step=Counter(), reused=Counter(),
                     pending_draws=0, recent_pending=0, usage={a:meter() for a in ARMS})
    for d in (root/"proposals").glob("*/*/*"):
        if not d.is_dir() or d.parent.parent.name not in tasks:
            continue
        done = read(d/"done.json")
        if done:
            proposals["done"] += 1
            proposals["by_step"][str(int(d.parent.name)+1)] += 1
            proposals["reused"].update(done.get("reused",[]))
        changed = age(d)
        for path in d.glob("*/*/physical.jsonl"):
            measure(path.parent, proposals["usage"][path.parent.parent.name])
            changed = min(changed if changed is not None else float("inf"),age(path.parent))
        if not done:
            proposals["pending_draws"] += 1
            proposals["recent_pending"] += int(changed is not None and changed <= recent)
    return dict(at=datetime.fromtimestamp(now,timezone.utc).isoformat(), design=design["id"], tasks=len(tasks),
                latest=latest[1], latest_age_s=int(now-latest[0]) if latest[0] else None,
                recent_s=recent, full=full, open_jobs=running, attempt_errors=errors, proposals=proposals,
                pairs={a+"-"+b:compare(scores,(a,b)) for a,b in combinations(ARMS,2)},
                all_four=compare(scores,ARMS))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=DEFAULT)
    parser.add_argument("--recent", type=int, default=300, help="Recent activity threshold in seconds")
    args = parser.parse_args()
    print(json.dumps(summarize(args.root, args.recent), ensure_ascii=False))
