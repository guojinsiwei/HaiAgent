"""Replicate the historical list assay on free text and tool arguments."""
import itertools
import math
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor
from deep import C, H, call, held, json, read, route, save

OUT = H / "dispersion"
OLD = C / "validate" / "dispersion" / "results.json"
CFG = dict(group="normal", model="deepseek-v4.1-flash-1214")
SYSTEM = "Give ONLY the list in lower case with spaces, no explanation."
USER = "Invent eight unrelated five-letter English nouns to illustrate a vocabulary lesson. Avoid names."
TOOL = dict(type="function", function=dict(name="pick", description="Submit the list in one string.",
            parameters=dict(type="object", properties=dict(items=dict(type="string")), required=["items"])))
N = 12
TEMPS = (0.3, 1.2)


def request(mode):
    user = USER + (" Call pick exactly once with the list." if mode == "tool" else "")
    msg = dict(messages=[dict(role="system", content=SYSTEM), dict(role="user", content=user)],
               max_tokens=90)
    if mode == "tool":
        msg["tools"] = [TOOL]
    return msg


def draw(mode, i, t):
    meta = dict(task="list_dispersion", arm=mode, role="sampling_check",
                step=i, attempt=1, temperature=t)
    ans, line = call(OUT / mode, meta, CFG, request(mode), deadline=time.monotonic()+65)
    value = None
    if ans and mode == "text":
        value = ans["content"]
    if ans and mode == "tool" and len(ans["calls"]) == 1:
        value = json.loads(ans["calls"][0]["function"]["arguments"]).get("items")
    words = re.findall("[a-z]+", value.lower()) if isinstance(value, str) else []
    return dict(i=i, t=t, mode=mode, uid=line["uid"], words=words,
                model=line["returned"], error=line.get("error"), tokens=line.get("tokens"),
                charge=line["charge"], unknown=line.get("unknown", False))


def stats(g):
    if not g:
        return {}
    overlap = sum(len(set(a) & set(b)) for a,b in itertools.combinations(g, 2))
    return dict(n=len(g), first=len({a[0] for a in g}), vocab=len(set().union(*g)),
                length=sum(map(len,g))/len(g), eight=sum(len(a)==8 for a in g),
                mean_overlap=overlap/max(1, math.comb(len(g),2)))


def analyze(rows):
    groups = [[x["words"] for x in rows if x["t"] == t and x["words"]] for t in TEMPS]
    both = {str(t):stats(g) for t,g in zip(TEMPS, groups)}
    result = dict(raw=both, models=sorted({r["model"] for r in rows if r.get("model")}))
    if min(map(len, groups)) < 2:
        return result
    k = min(8, min(len(w) for group in groups for w in group))
    result.update(prefix=k, normalized={str(t):stats([w[:k] for w in g]) for t,g in zip(TEMPS,groups)})
    if len(groups[0]) != len(groups[1]):
        return result
    # Exact paired swaps, pooling counts by word. Overlap means the expected
    # number of tokens shared across two draws after converting both to sets.
    def diff(a,b):
        x,y = stats(a),stats(b)
        return (y["vocab"]-x["vocab"], x["mean_overlap"]-y["mean_overlap"])
    def pvalues(a,b):
        observed = diff(a,b)
        ge = [0,0]
        for bits in itertools.product((0,1),repeat=len(a)):
            left,right = zip(*[(y,x) if z else (x,y) for x,y,z in zip(a,b,bits)])
            delta = diff(left,right)
            for j in range(2):
                ge[j] += delta[j] >= observed[j]-1e-10
        return dict(vocabulary_increase=ge[0]/2**len(a), overlap_decrease=ge[1]/2**len(a))
    result["one_sided_p"] = pvalues(*groups)
    result["normalized_one_sided_p"] = pvalues(*[[w[:k] for w in g] for g in groups])
    return result


if __name__ == "__main__":
    if held():
        raise RuntimeError("hold")
    OUT.mkdir(exist_ok=False)
    modes = ["text", "tool"]
    for m in modes:
        (OUT/m).mkdir()
    save(OUT/"design.json", dict(config=CFG, requests={m:request(m) for m in modes},
         pairs=N, temperatures=TEMPS, comparison="paired one-sided randomization within mode"))
    past = analyze(sorted(read(OLD), key=lambda x:x["i"]))
    save(OUT/"historical.json", past)
    print("historical",past,flush=True)
    conn, proof = route.connect()
    conn.close()
    print("pinned", proof["peer"], proof["origins"], flush=True)
    rows = []
    with ThreadPoolExecutor(4) as pool:
        for i in range(N):
            if held():
                raise RuntimeError("hold")
            combos = list(itertools.product(modes, TEMPS))
            random.SystemRandom().shuffle(combos)
            batch = list(pool.map(lambda x:draw(x[0], i, x[1]), combos))
            rows.extend(batch)
            save(OUT/"draws.json",rows)
            print(len(rows),[r["error"] for r in batch if r["error"]],flush=True)
            if any(r["unknown"] for r in batch) or sum(bool(r["error"]) for r in rows)>=3:
                break
    for m in modes:
        data = analyze([r for r in rows if r["mode"] == m])
        save(OUT/m/"result.json",data)
        print(m,data,flush=True)
