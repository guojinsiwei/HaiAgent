"""Short paired sampling check. No benchmark tasks, retries or tool execution."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import random
import re
import time

from qualify import H, call, held, route, save

ROOT = H / "calibrate"
MODELS = ("deepseek-v4.1-flash-1214", "deepseek-v4.1-flash")
TEMPS = (0.3, 1.2)
N = 20
PROMPT = ("A Python function reads a JSON configuration file and returns a dictionary. "
          "Suggest one concise, idiomatic snake_case name for this function. "
          "Call pick exactly once with the name only. No commentary.")
TOOL = dict(type="function", function=dict(name="pick", description="Submit the function name.",
            parameters=dict(type="object", properties=dict(name=dict(type="string")), required=["name"])))
ARGS = dict(messages=[dict(role="user", content=PROMPT)], tools=[TOOL], max_tokens=128)


def draw(folder, cfg, i, t):
    meta = dict(task="temperature_calibration", arm="paired", role="tool_sampling",
                step=i, attempt=1, temperature=t)
    result, line = call(folder, meta, cfg, ARGS, deadline=time.monotonic()+60)
    name = None
    if result and len(result["calls"]) == 1:
        value = json.loads(result["calls"][0]["function"]["arguments"]).get("name")
        if isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_]*", value.strip()):
            name = value.strip()
    return dict(i=i, t=t, name=name, uid=line["uid"], returned=line.get("returned"),
                charge=line["charge"], tokens=line.get("tokens"), error=line.get("error"),
                unknown=line.get("unknown", False), echo=line.get("echo"))


def test(pairs):
    """Exact one-sided, within-pair permutation test for Gini-Simpson difference."""
    n = len(pairs)
    lo, hi = (Counter(p[i] for p in pairs) for i in (0, 1))
    if n < 2:
        return dict(n=n, passed=False)
    # Squared-count difference factors into a pooled (fixed) count times a signed count.
    pooled = lo + hi
    weights = [pooled[a] - pooled[b] for a, b in pairs]
    observed = sum(weights)
    dist = Counter({0: 1})
    for w in weights:
        nxt = Counter()
        for k, f in dist.items():
            nxt[k+w] += f
            nxt[k-w] += f
        dist = nxt
    p = sum(v for k, v in dist.items() if k >= observed) / (2**n)
    den = n*(n-1)
    dis = [1-sum(c*(c-1) for c in counts.values())/den for counts in (lo, hi)]
    assert abs(dis[1]-dis[0]-observed/den) < 1e-10
    return dict(n=n, unique=[len(lo), len(hi)], counts=[dict(lo), dict(hi)],
                diversity=dis, difference=observed/den, exact_one_sided_p=p,
                passed=n == N and observed > 0 and p <= 0.025)


def run(model):
    folder = ROOT / model
    folder.mkdir()
    cfg = dict(group="normal", model=model)
    rows, pairs = [], []
    with ThreadPoolExecutor(4) as pool:
        for step in range(0, N, 2):
            if held():
                raise RuntimeError("hold")
            tasks = []
            for i in range(step, step+2):
                order = list(TEMPS)
                random.SystemRandom().shuffle(order)
                tasks.extend(pool.submit(draw, folder, cfg, i, t) for t in order)
            batch = [f.result() for f in tasks]
            rows.extend(batch)
            for i in range(step, step+2):
                pair = {r["t"]: r["name"] for r in batch if r["i"] == i}
                if all(pair.values()):
                    pairs.append(tuple(pair[t] for t in TEMPS))
            save(folder/"draws.json", rows)
            print(model, len(rows), "valid pairs", len(pairs), flush=True)
            if any(not r["name"] for r in batch):
                break
    stats = test(pairs)
    save(folder/"result.json", dict(model=model, temperatures=TEMPS, draws=rows, stats=stats))
    print(model, stats, flush=True)
    return stats["passed"] or any(r["error"] or r["unknown"] for r in rows)


if __name__ == "__main__":
    assert N*2*len(MODELS) <= 120
    if held():
        raise RuntimeError("hold")
    conn, proof = route.connect()
    conn.close()
    print("pinned", proof["peer"], proof["origins"], flush=True)
    ROOT.mkdir(exist_ok=False)
    save(ROOT/"design.json", dict(models=MODELS, group="normal", args=ARGS, pairs=N,
         temperatures=TEMPS, alpha_per_model=0.025, statistic="unbiased pairwise mismatch",
         test="one sided paired exact randomization", fallback="only if first model unqualified"))
    for model in MODELS:
        if run(model):
            break
