"""Report the randomized pair2 panel, preserving unsteered fallback decisions.

Usage: python delta_pair_report.py [delta01/pair2] [--full]
The primary comparison uses the intersection of all four arms. A direction
averages its observed rotations, a family averages its two directions, and
each family gets one vote. Sign flips require all 72 matched rotations.
"""
import argparse
import itertools
import json
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path
from statistics import mean

DEFAULT = Path(__file__).resolve().parent / "delta01" / "pair2"
ARMS = ("none", "bank", "delta_none", "delta_bank")
CONTRASTS = {
    "delta_bank-bank": (0,-1,0,1),
    "delta_none-none": (-1,0,1,0),
    "bank-none": (-1,1,0,0),
    "delta_bank-delta_none": (0,0,-1,1),
    "interaction": (1,-1,-1,1),
}


def _read(path):
    return json.loads(path.read_bytes())


def _valid(x):
    return (isinstance(x, list) and 1 <= len(x) <= 4 and
            all(type(k) is int and 0 <= k < 4 for k in x) and len(x) == len(set(x)))


def _metrics(r, stage):
    xs = r["decisions"][stage]
    prior, current = r["hint"], r["answer"]
    result = dict(width=len(xs), both=int(prior in xs and current in xs),
                  current=int(current in xs), prior=int(prior in xs),
                  other_unverified=sum(x >= 2 for x in xs),
                  current_first=int(xs[0] == current), prior_first=int(xs[0] == prior))
    if stage:
        omitted = current not in r["decisions"][0]
        # Unconditional fractions among matched rows. Divide by initially
        # omitted mass only if a conditional reopening probability is needed.
        result.update(reopened=int(omitted and current in xs),
                      still_missing=int(omitted and current not in xs))
    return result


def _contrast(ds, exact):
    out = dict(delta=round(float(mean(ds)),6), up=sum(x > 0 for x in ds),
               tied=ds.count(0), down=sum(x < 0 for x in ds))
    if exact:
        observed = abs(sum(ds))
        extreme = sum(abs(sum(v*s for v,s in zip(ds,signs))) >= observed
                      for signs in itertools.product((-1,1), repeat=len(ds)))
        out["p_two_sided_unadjusted"] = extreme / (2**len(ds))
    return out


def _panel(rows, stage):
    blocks = defaultdict(list)
    for key, group in rows.items():
        pair, direction, _ = key
        if all(a in group and len(group[a]["decisions"]) > stage and
               all(_valid(x) for x in group[a]["decisions"][:stage+1]) for a in ARMS):
            blocks[pair,direction].append(group)
    matched = sum(map(len,blocks.values()))
    ids = [i for i in range(9) if blocks[i,0] and blocks[i,1]]
    used = [g for i in ids for d in (0,1) for g in blocks[i,d]]
    out = dict(matched_blocks=matched, used_blocks=len(used), families=ids,
               complete_families=[i for i in ids if all(len(blocks[i,d])==4 for d in (0,1))],
               coverage=[[len(blocks[i,0]),len(blocks[i,1])] for i in range(9)],
               exact_test=matched==72,
               accepted_in_used={a:sum(g[a]["accepted"] for g in used) for a in ARMS[2:]})
    if not ids:
        return out
    grouped = {}
    for i in ids:
        grouped[i] = {}
        for a in ARMS:
            obs = [[_metrics(g[a], stage) for g in blocks[i,d]] for d in (0,1)]
            grouped[i][a] = {k:mean(mean(Fraction(r[k]) for r in v) for v in obs)
                             for k in obs[0][0]}
    fields = grouped[ids[0]][ARMS[0]]
    out["means"] = {a:{k:round(float(mean(grouped[i][a][k] for i in ids)),6)
                       for k in fields} for a in ARMS}
    out["contrasts"] = {label:{
        k:_contrast([sum(w*grouped[i][a][k] for a,w in zip(ARMS,weights)) for i in ids], matched==72)
        for k in fields} for label,weights in CONTRASTS.items()}
    out["by_family"] = {i:{a:{k:float(v) for k,v in values.items()}
                           for a,values in table.items()} for i,table in grouped.items()}
    return out


def summarize(path=DEFAULT):
    root = Path(path)
    plan = _read(root/"design.json")
    rows = defaultdict(dict)
    missing, malformed = [], []
    stats = {a:Counter(expected=72, done=0, early_valid=0, reveal_valid=0) for a in ARMS}
    slots, seen = {}, set()
    for j in plan["spec"]["jobs"]:
        a = ("delta_" if j["delta"] else "") + j["arm"]
        key = (j["pair"],j["hint"],j["rep"])
        slot = (*key,a)
        shared = (j["source"],j["target"],j["answer"],j["order"])
        if (a not in ARMS or slot in seen or not 0 <= key[0] < 9 or key[1] not in (0,1)
                or not 0 <= key[2] < 4 or j["answer"] != 1-key[1]
                or sorted(j["order"]) != list(range(4)) or slots.setdefault(key,shared) != shared):
            raise ValueError(f"invalid or mismatched registration {slot}")
        seen.add(slot)
        target = root/j["target"]/a/str(j["rep"])/"done.json"
        if not target.exists():
            missing.append(slot)
            continue
        r = _read(target)
        if (r["plan"] != plan["id"] or r["method"] != a or any(r[k]!=v for k,v in j.items())
                or (type(r["accepted"]) is not bool if j["delta"] else r["accepted"] is not None)):
            raise ValueError(f"mismatched decision {target}")
        count = stats[a]
        count["done"] += 1
        if j["delta"]:
            count["accepted" if r["accepted"] else "fallback"] += 1
            decisions = {m["decision"] for m in r.get("memory",[])}
            for action in decisions:
                count["declared_"+action] += 1
            count["any_memory_review"] += int(bool(decisions))
        rows[key][a] = r
        for n,name in enumerate(("early","reveal")):
            if len(r["decisions"]) <= n or not _valid(r["decisions"][n]):
                malformed.append((*slot,name))
                break
            count[name+"_valid"] += 1
    if len(seen)!=288:
        raise ValueError("pair2 requires 9 families x 2 directions x 4 rotations x 4 arms")
    for a,count in stats.items():
        count["missing"] = 72-count["done"]
        if a.startswith("delta_"):
            count["acceptance"] = round(count["accepted"]/count["done"],6) if count["done"] else None
    return dict(plan=plan["id"], arms={a:dict(v) for a,v in stats.items()}, missing=missing,
                malformed=malformed, early=_panel(rows,0), reveal=_panel(rows,1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", default=DEFAULT)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    result = summarize(args.path)
    if not args.full:
        for stage in ("early","reveal"):
            item = result[stage]
            item.pop("by_family",None)
            if "contrasts" in item:
                item["contrasts"] = {k:{f:v for f,v in fields.items() if f in
                    ("width","both","current","other_unverified","current_first","prior_first")}
                    for k,fields in item["contrasts"].items() if k in ("delta_bank-bank","interaction")}
    print(json.dumps(result,separators=(",",":")))
