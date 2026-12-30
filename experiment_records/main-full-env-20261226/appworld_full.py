"""Full AppWorld host metadata and no-model controls on example-host. Never expose grader data."""
import argparse
import collections
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import types

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
CHECKS = BASE / "main-five-env-20261226"
RUN = (BASE / "dv4-original-25-20261219/live").resolve()
SPLITS = {"test_normal": 168, "test_challenge": 417}
DATA = RUN / "assets/assets/data"

def require(ok, label):
    if not ok:
        raise RuntimeError(label)

def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def load(path):
    return json.loads(path.read_bytes())

def freeze(path, obj):
    if path.exists():
        require(load(path) == obj, "existing snapshot differs: "+path.name)
        return
    with path.open("x", encoding="utf8") as fp:
        json.dump(obj, fp, indent=2, sort_keys=True)
        fp.write("\n")

def bootstrap():
    pins = {
        CHECKS/"suite.py": "5a1922ad569ee4a66cdbaac488a9a01f42eef8e780c1235a5b71c3b2ca30b9ba",
        CHECKS/"preflight.py": "883b0a988f8230264c5f12c2bdd7ed519a8b2b9a806a7955641283fb0e318766",
        RUN/"delta2_evo/datasets/host.py": "5352512c4ba08e02338f7b2057e785c3ebb3a6de0ecec29d4e7bb7b7fa939d34",
        RUN/"delta2_evo/datasets/build.py": "f85712009bb64ad23ed0720b0c452d751b65aea563db62cff6afc5fa9f25b938",
        RUN/"app_plan.py": "d53a21a2d460707f070f37f382d5f54cf2c3b31a40207c2180f655857efa9240",
    }
    for path, digest in pins.items():
        require(sha(path) == digest, "unregistered source: "+str(path))
    sys.path[:0] = [str(CHECKS), str(RUN)]
    from delta2_evo.datasets import host
    import app_plan, preflight, suite
    for mod in (host, app_plan, preflight, suite):
        require(Path(mod.__file__).resolve() in pins, "unexpected module: "+mod.__name__)
    for name, expected in app_plan.RUNTIME.items():
        require(sha(host.APP/name) == expected, "runtime drift: "+name)
    require(host.image_id(app_plan.TAG) == app_plan.IMAGE, "AppWorld local image")
    return host, app_plan, preflight, suite

def splits():
    scenarios = set()
    result = {}
    for split,n in {**SPLITS, "train":90, "dev":57}.items():
        p = DATA/"datasets"/(split+".txt")
        ids = [s.strip().split(":")[0] for s in p.read_text().splitlines() if s.strip()]
        require(len(ids) == len(set(ids)) == n, split)
        require(all(re.fullmatch("[a-f0-9]{7}_[123]", t) for t in ids), "bad id: "+split)
        prefix = collections.Counter(t.rsplit("_",1)[0] for t in ids)
        require(set(prefix.values()) == {3} and not scenarios.intersection(prefix), "scenario overlap: "+split)
        scenarios.update(prefix)
        if split in SPLITS:
            result[split] = ids
    return result

def inspect_data(plan):
    require(all((DATA/f).read_text().strip() == "0.1.0" for f in ["version.txt", "base_dbs/version.txt"]), "data version")
    dbs = sorted((DATA/"base_dbs").glob("*.db"))
    require(len(dbs) == 12, "base database set")
    for db in dbs:
        with sqlite3.connect(db.as_uri()+"?mode=ro&immutable=1", uri=True) as conn:
            require(conn.execute("PRAGMA quick_check").fetchall()==[("ok",)], "database "+db.name)
    for docs in ["openapi", "standard", "function_calling"]:
        require(any(p.is_file() and p.stat().st_size for p in (DATA/"api_docs"/docs).rglob("*")), docs)
    previous = {x["row"]["task"] for x in load(CHECKS/"catalog.json")["rows"] if x["row"]["benchmark"]=="appworld"}
    rows = []
    for split,ids in splits().items():
        for task in ids:
            d = DATA/"tasks"/task
            spec = load(d/"specs.json")
            require(spec.get("instruction") and spec.get("datetime") and (spec.get("supervisor") or spec.get("main_user"))
                    and spec.get("db_version")=="0.1.0", "invalid task: "+task)
            # No solutions or private checker contents are read.
            for name in ("evaluation.py","answer.json","metadata.json","public_data.json","private_data.json","test_data.json"):
                path = d/"ground_truth"/name
                require(path.is_file() and path.stat().st_size>0 and not path.is_symlink(), "missing grader: "+task+" "+name)
            require(not any(p.is_symlink() for p in (d/"dbs").rglob("*")), "db symlink: "+task)
            tables = sorted((d/"dbs").glob("*.jsonl"))
            require({p.stem for p in tables}=={p.stem for p in dbs}, "missing task tables: "+task)
            db_hash = hashlib.sha256()
            for table in tables:
                db_hash.update((table.name+" "+sha(table)+"\n").encode())
            rows.append(dict(id="appworld:"+task, task=task, benchmark="appworld", split=split, sourceSplit=split,
                group="appworld:"+task.rsplit("_",1)[0], workdir="/app", image_id=plan.IMAGE, spec=sha(d/"specs.json"),
                db_sha256=db_hash.hexdigest(), in_75=task in previous))
    require(len(rows)==585 and sum(r["in_75"] for r in rows)==15, "inventory")
    return rows

def runner(host, split):
    """Keep the original staging and grader intact. Only select the requested official test split."""
    require(split in SPLITS, "test split required")
    if split=="test_normal":
        return host.appworld
    src = inspect.getsource(host.public_world)
    require(src.count("datasets/test_normal.txt")==1 and src.count("test_normal")==2, "split guard drift")
    namespace = dict(vars(host))
    exec(compile(src.replace("test_normal",split), "<appworld-test-split>", "exec"), namespace)
    return types.FunctionType(host.appworld.__code__, namespace)

class AppWorld:
    def __init__(self):
        self.host, self.plan, self.controls, self.suite = bootstrap()
        self.node = RUN/"assets/node"
        self.rows = {r["id"]:r for r in inspect_data(self.plan)}
        self.run = {s:runner(self.host,s) for s in SPLITS}

    def evaluate(self, key, audit, scratch, solve, experiment):
        row = self.rows[key]
        split = row["split"]
        require(audit.is_absolute() and scratch.is_absolute() and not scratch.exists() and not audit.exists(), "fresh paths")
        audit.mkdir(parents=True)
        scratch.mkdir(parents=True)
        job = dict(task=key,benchmark="appworld",experiment=experiment,group=row["group"],split=split)
        def invoke(spec):
            return solve(self.suite.isolate(row, spec))
        env,score = self.run[split](row["task"],job,scratch,invoke,DATA,row["image_id"])
        report = load(scratch/"grade/result.json")
        require(score==self.host.app_score(report), "official score")
        result = dict(id=key, environment=env, split=split, score=score, **{k:report[k] for k in ("success","pass_count","total_count")})
        freeze(audit/"official.json", result)
        return result

    def empty(self, split):
        row = next(r for r in self.rows.values() if r["split"]==split and not r["in_75"])
        out = HERE/(split+"-empty.json")
        if not out.exists():
            trial = Path(tempfile.mkdtemp(dir=HERE, prefix=split+"-"))
            audit = trial/"audit"
            with tempfile.TemporaryDirectory(dir=trial) as t:
                result=self.evaluate(row["id"],audit,Path(t)/"case",
                    lambda spec:self.controls.probe(self,row,audit,spec),"appworld-full-offline-check")
                require(result["score"]==0, "empty submission unexpectedly passed")
            freeze(out,dict(task=row["task"],split=split,audit=str(audit.relative_to(HERE)),
                checks=self.controls.evidence(audit),model_requests=0,code=sha(__file__)))
        meta=load(out)
        a=HERE/meta["audit"]
        require(meta["task"]==row["task"] and meta["checks"]==self.controls.evidence(a) and meta["code"]==sha(__file__), "control drift")
        iso=load(a/"isolation.json")
        require(iso["verified"] and iso["network"]=="internal" and iso["image"]==row["image_id"] and iso["model_requests"]==0, "isolation")
        print(split, load(a/"official.json"),flush=True)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--smoke",action="store_true")
    args=ap.parse_args()
    os.umask(0o077)
    app = AppWorld()
    rows = list(app.rows.values())
    freeze(HERE/"tasks.json",rows)
    freeze(HERE/"inventory.json",dict(image_id=app.plan.IMAGE, tag=app.plan.TAG, version="0.1.0", data=str(DATA),
        counts=SPLITS,scenarios={s:n//3 for s,n in SPLITS.items()},runtime=app.plan.RUNTIME, tasks_sha256=sha(HERE/"tasks.json"),
        splits_sha256={s:sha(DATA/"datasets"/(s+".txt"))for s in (*SPLITS,"train","dev")},model_requests=0))
    print("verified",len(rows),sha(HERE/"tasks.json"),flush=True)
    if args.smoke:
        for split in SPLITS:
            app.empty(split)

if __name__=="__main__":
    main()
