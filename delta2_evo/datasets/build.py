"""Deterministic, group-disjoint training and validation from public train IDs only."""
import argparse
import hashlib
import json
from collections import defaultdict
from itertools import zip_longest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SWE_REV = "bb94ed9e39bbeb96a7fcbfb533b80f25a7fd59cb"
SWE_SHA = "60569cea74bb281f7a5579467436a2bc1932c6e0c5f2f7fa0d084392abd9ad97"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def sources():
    app, gym = [json.loads((ROOT / f"{name}-index.json").read_bytes())
                for name in ("appworld", "swegym")]
    app_groups = defaultdict(list)
    for task in app["train"]:
        app_groups[task.rsplit("_", 1)[0]].append(task)
    groups = {"appworld": app_groups, "swegym": gym["train"]}
    if (app["version"] != "0.1.0" or gym["revision"] != SWE_REV or gym["sha256"] != SWE_SHA
            or digest(groups) != "6b637fb3ea4a807115f24c6023fba9649ed107f2003e828306faa06a9d57019b"):
        raise ValueError("unregistered train index")
    return groups


def round_robin(groups, ids, key):
    # One member from each group before sampling the next one. This keeps the
    # pilot diverse even if one project accounts for most of the full corpus.
    columns = [sorted(groups[name], key=key) for name in ids]
    for row in zip_longest(*columns):
        yield from ((name, task) for name, task in zip(ids, row) if task is not None)


def build(seed="delta2-evo-v1", train=12, validation=6):
    if not seed or not all(x is None or type(x) is int and x > 0 for x in (train, validation)):
        raise ValueError("positive sample counts and a nonempty seed required")
    rows = []
    for benchmark, groups in sources().items():
        key = lambda name: digest([seed, benchmark, name])
        ids = sorted(groups, key=key)
        # Never move a validation group into training when the pilot expands.
        n = max(1, round(len(ids) / 5))
        for split, names, count in [("train", ids[n:], train), ("validation", ids[:n], validation)]:
            pairs = list(round_robin(groups, names, key))
            if count is not None and len(pairs) < count:
                raise ValueError(f"{benchmark} {split} only has {len(pairs)} tasks")
            for group, task in pairs[:count]:
                rows.append(dict(id=f"{benchmark}:{task}", benchmark=benchmark, task=task,
                                 group=f"{benchmark}:{group.lower()}", split=split, sourceSplit="train"))
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("duplicate task")
    return dict(version=1, seed=seed, tasks=rows)


def read_manifest(path):
    manifest = json.loads(Path(path).read_bytes())
    sizes = [sum(row["split"] == split and row["benchmark"] == "appworld"
                 for row in manifest["tasks"]) for split in ("train", "validation")]
    if len(manifest["tasks"]) == 2528:
        sizes = (None, None)
    if manifest != build(manifest["seed"], *sizes):
        raise ValueError("manifest differs from pinned, grouped train selection")
    return manifest


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--seed", default="delta2-evo-v1")
    p.add_argument("--train", type=int, default=12)
    p.add_argument("--validation", type=int, default=6)
    p.add_argument("--all", action="store_true", help="Use every task in both train indexes")
    a = p.parse_args()
    result = build(a.seed, None, None) if a.all else build(a.seed, a.train, a.validation)
    with a.output.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, indent=2)
        f.write("\n")
    print(json.dumps({"tasks": len(result["tasks"]), "sha256": digest(result)}))
