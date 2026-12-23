"""Pair identical tasks, decompose usage, and report sensitivity to task selection."""
import itertools
import json
import random
import statistics
from pathlib import Path

BASE = Path(__file__).resolve().parent
raw = json.loads((BASE / "observations.json").read_text(encoding="utf-8-sig"))
r5 = raw["r5"]["tasks"]
r51 = raw["r51"]["tasks"]
paired = [t for t in r5 if r5[t]["score"] is not None and r51[t]["score"] is not None]
assert len(paired) == 11 and all(r5[t]["score"] == r51[t]["score"] for t in paired)


def advised(t):
    return any(e["event"] == "r5_recommendation" for e in r51[t]["policy"])


def sensitivity(tasks):
    a = [r5[t]["tokens"] for t in tasks]
    b = [r51[t]["tokens"] for t in tasks]
    d = [y - x for x, y in zip(a, b)]
    n = len(d)
    rng = random.Random(20261215)
    draws = [rng.choices(range(n), k=n) for _ in range(50_000)]
    ratios = sorted(sum(b[i] for i in ix) / sum(a[i] for i in ix) - 1 for ix in draws)
    loo = [(sum(b)-y)/(sum(a)-x)-1 for x, y in zip(a,b)]
    flips = itertools.product((-1,1),repeat=n)
    p = sum(abs(sum(s*v for s,v in zip(signs,d)))>=abs(sum(d)) for signs in flips)/2**n
    return dict(more_expensive=sum(v>0 for v in d), median_delta=statistics.median(d),
                relative_delta=sum(b)/sum(a)-1, relative_leave_one_out_range=[min(loo),max(loo)],
                paired_task_resample_percentile95=[ratios[1250],ratios[-1251]],
                exact_sign_flip_p=p)


def summarize(tasks, use_stats=False):
    def totals(source):
        def collect(key, names):
            return {name:{field:sum(source[t][key].get(name,{}).get(field,0) for t in tasks)
                          for field in ("requests","tokens")} for name in names}
        roles = sorted(set().union(*(d[t]["roles"] for d in (r5, r51) for t in tasks)))
        return dict(requests=sum(source[t]["requests"] for t in tasks),
                    tokens=sum(source[t]["tokens"] for t in tasks),
                    intents=sum(source[t]["intents"] for t in tasks),
                    by_role=collect("roles",roles),
                    by_phase=collect("phases",("pre_edit","post_edit","completion")),
                    usage={k:sum(source[t]["usage"][k] for t in tasks) for k in source[tasks[0]]["usage"]})
    a,b = totals(r5),totals(r51)
    def subtract(x,y):
        if isinstance(x,dict):
            return {k:subtract(v,y[k]) for k,v in x.items()}
        return y-x
    out = dict(tasks=tasks,r5=a,r51=b,delta=subtract(a,b))
    if use_stats:
        out["sensitivity"] = sensitivity(tasks)
    return out


def main():
    out = {
        "all":summarize(paired,True),
        "joint_pass":summarize([t for t in paired if r5[t]["score"]],True),
        "joint_fail":summarize([t for t in paired if not r5[t]["score"]],True),
        "recommendation":summarize([t for t in paired if advised(t)]),
        "no_recommendation":summarize([t for t in paired if not advised(t)]),
        "incomplete":[t for t in r5 if t not in paired]
    }
    (BASE / "comparison.json").write_text(json.dumps(out, indent=2)+"\n",encoding="utf-8")
    for t in paired:
        a,b=r5[t],r51[t]
        print(t,a["score"],a["tokens"],b["tokens"],b["tokens"]-a["tokens"],
              b["phases"]["completion"]["tokens"]-a["phases"]["completion"]["tokens"],
              " ".join(e["action"] for e in b["policy"] if e["event"]=="r5_recommendation"))
    print(out["all"]["sensitivity"])


if __name__=="__main__":
    main()
