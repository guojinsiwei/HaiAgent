"""Prepare SWE-Gym assets, without sending model requests or reading answers.

From the new training root with the existing evaluator venv:
    venv/bin/python -B gym_plan.py plan
    venv/bin/python -u -B gym_plan.py prepare --workers 2
The trainer may start consuming gym_ready.json before preparation completes.
"""
import argparse
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import time

ROOT = Path(__file__).resolve().parent
if not (ROOT / "delta2_evo").is_dir():
    sys.path.insert(0, str(ROOT.parent))
from delta2_evo.datasets.build import SWE_SHA, build, digest

SEED = "delta2-evo-v1"
SIZES = {"train": 100, "validation": 15}
PLAN = ROOT / "gym_plan.json"
READY = ROOT / "gym_ready.json"
STATE = ROOT / "gym_prepare.json"
MANIFEST = ROOT / "gym_manifest.json"
SHA = re.compile(r"sha256:[0-9a-f]{64}")


def read(path):
    return json.loads(path.read_bytes())


def save(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf8")
    tmp.replace(path)


def exclude(history):
    # All 12 previous training images saw a paid request, including three
    # interrupted attempts without an official grade. Keep held-out repos.
    ids = {t["id"] for t in build(SEED)["tasks"]
           if t["benchmark"] == "swegym" and t["split"] == "train"}
    for directory in history.glob("delta2-evo-*/study"):
        for file in directory.glob("results/*/official.json"):
            ids.add(read(file)["id"])
        for file in directory.glob("attempts/*/*/job.json"):
            if (file.parent / "audit" / "provider-events.jsonl").exists():
                ids.add(read(file)["task"])
    return sorted(t for t in ids if t.startswith("swegym:"))


def select(manifest, excluded):
    tasks, reserves = [], []
    for split, n in SIZES.items():
        rows = [r for r in manifest["tasks"] if r["benchmark"] == "swegym"
                and r["split"] == split and r["id"] not in excluded]
        if len(rows) < n:
            raise ValueError("insufficient distinct " + split + " tasks")
        tasks.extend(rows[:n])
        # Keep the order of the original split. Never replace a validation
        # task with a task from a training repository, or vice versa.
        reserves.extend(rows[n:n + (48 if split == "train" else 12)])
    return dict(version=1, seed=SEED, manifest=digest(manifest),
                train_count=SIZES["train"], validation_count=SIZES["validation"],
                excluded=excluded, tasks=tasks, reserves=reserves)


def plan(manifest_only=False):
    full = build(SEED, train=None, validation=None)
    if MANIFEST.exists():
        if read(MANIFEST) != full:
            raise ValueError("unexpected gym_manifest.json")
    else:
        save(MANIFEST, full)
    if manifest_only:
        return
    selected = select(full, exclude(ROOT.parent))
    if PLAN.exists():
        if read(PLAN) != selected:
            raise ValueError("existing plan differs; refusing to change selection")
    else:
        if READY.exists() or STATE.exists():
            raise ValueError("missing plan for existing state")
        save(PLAN, selected)
    print("GYM_PLAN", digest(selected), SIZES, "excluded", len(selected["excluded"]))
    return selected


def docker(*args):
    return sp.check_output(["docker", *args], text=True, timeout=45).strip()


def names(row):
    target = "sweb.eval.x86_64." + row["task"].lower() + ":latest"
    return "xingyaoww/" + target.replace("__", "_s_"), target


def image(ref):
    info = sp.run(["docker", "image", "inspect", "-f", "{{.Id}} {{json .RepoDigests}}", ref],
                  text=True, capture_output=True, timeout=45)
    if info.returncode:
        if "no such" in info.stderr.lower():
            return None
        raise RuntimeError("docker inspect failed")
    ident, raw = info.stdout.strip().split(" ", 1)
    if not SHA.fullmatch(ident):
        raise ValueError("invalid image id")
    return ident, json.loads(raw) or []


def pin(row, pull=True):
    src, dst = names(row)
    origin, local = image(src), image(dst)
    if not origin and pull and not local:
        with (ROOT / "gym_pulls" / (row["task"] + ".log")).open("ab") as log:
            for attempt in range(2):
                if held():
                    raise InterruptedError("hold")
                try:
                    sp.run(["docker", "pull", src], timeout=1800, stdout=log, stderr=sp.STDOUT)
                except sp.TimeoutExpired:
                    pass
                origin = image(src)
                if origin:
                    break
                if not attempt:
                    time.sleep(8)
    if not origin:
        raise ValueError("missing canonical image")
    ident, refs = origin
    matches = [s for s in refs if s.startswith(src.split(":")[0] + "@")
               and SHA.fullmatch(s.split("@")[-1])]
    if not matches:
        raise ValueError("missing registry digest")
    if pull and not image(dst):
        docker("tag", ident, dst)
    if not image(dst) or image(dst)[0] != ident or image(src)[0] != ident:
        raise ValueError("canonical and evaluator tags differ")
    return {**row, "image_id": ident}, dict(source=src, target=dst, repo_digests=matches)


def check_specs(rows):
    import pyarrow.parquet as pq
    from swebench.harness import run_evaluation as grading
    from delta2_evo.datasets.host import FORK
    repo = Path(grading.__file__).resolve().parents[2]
    if (sp.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip() != FORK
            or sp.check_output(["git", "diff", "HEAD", "--", "swebench"], cwd=repo)):
        raise ValueError("unexpected evaluator revision")
    file = ROOT / "assets" / "swegym.parquet"
    if hashlib.sha256(file.read_bytes()).hexdigest() != SWE_SHA:
        raise ValueError("unexpected SWE-Gym revision")
    data = {x["instance_id"]: x for x in pq.read_table(file).to_pylist()}
    bad = {}
    for r in rows:
        try:
            spec = grading.make_test_spec(data[r["task"]])
            if (spec.instance_id != r["task"].lower() or not spec.FAIL_TO_PASS
                    or spec.instance_image_key != names(r)[1]):
                raise ValueError("spec mismatch")
        except Exception as exc:
            bad[r["id"]] = "evaluation spec: " + type(exc).__name__
    if len(bad) == len(rows):
        raise ValueError("no valid official evaluation specifications")
    return bad


def held():
    return any((ROOT / s).exists() for s in ("HOLD", "USER-STOP", "GYM-HOLD"))


def room(mount):
    return (shutil.disk_usage(mount).free >= 200 * 2**30
            and shutil.disk_usage(ROOT).free >= 40 * 2**30)


def prepare(workers):
    data = plan()
    candidates = data["tasks"] + data["reserves"]
    by_id = {x["id"]: x for x in candidates}
    ready = read(READY) if READY.exists() else []
    old = read(STATE) if STATE.exists() else {}
    if old and old.get("plan") != digest(data):
        raise ValueError("plan changed")
    frozen, failures = old.get("frozen", {}), old.get("failures", {})
    failures.update(check_specs(candidates))
    ids = set()
    for previous in ready:
        key = previous["id"]
        current, meta = pin(by_id[key], pull=False)
        if current != previous or key in ids or key in failures:
            raise ValueError("invalid or missing frozen task " + key)
        ids.add(key)
        frozen[key] = meta
    counts = Counter(r["split"] for r in ready)
    if any(counts[s] > SIZES[s] for s in SIZES):
        raise ValueError("task quota exceeded")
    mount = docker("info", "--format", "{{.DockerRootDir}}")
    cached = set(docker("image", "ls", "--format", "{{.Repository}}:{{.Tag}}").splitlines())
    (ROOT / "gym_pulls").mkdir(exist_ok=True)
    remaining = [r for r in candidates if r["id"] not in ids | set(failures)]
    primary = {r["id"] for r in data["tasks"]}
    remaining.sort(key=lambda r: (r["id"] not in primary, names(r)[0] not in cached,
                                  r["split"] != "train"))
    inflight = {}

    def snapshot(status):
        save(READY, ready)
        save(STATE, dict(plan=digest(data), status=status, time=time.time(), pid=os.getpid(),
                         counts=counts, pulling=[r["id"] for r in inflight.values()],
                         failures=failures, frozen=frozen))

    status = "preparing"
    with ThreadPoolExecutor(workers) as pool:
        snapshot(status)
        while True:
            if held():
                status = "held"
            elif not room(mount):
                status = "disk_hold"
            while status == "preparing" and len(inflight) < workers:
                used = counts + Counter(r["split"] for r in inflight.values())
                row = next((r for r in remaining if used[r["split"]] < SIZES[r["split"]]), None)
                if not row:
                    break
                remaining.remove(row)
                inflight[pool.submit(pin, row)] = row
            if not inflight:
                break
            snapshot(status)
            for job in wait(inflight, timeout=30, return_when=FIRST_COMPLETED).done:
                key = inflight.pop(job)["id"]
                try:
                    item, meta = job.result()
                except InterruptedError:
                    status = "held"
                except (ValueError, sp.SubprocessError) as exc:
                    failures[key] = type(exc).__name__ + " " + str(exc)[:200]
                    print("SKIP", key, failures[key], flush=True)
                else:
                    ready.append(item)
                    frozen[key] = meta
                    counts[item["split"]] += 1
                    print("READY", key, item["image_id"], dict(counts), flush=True)
    if status == "preparing":
        status = "ready" if counts == Counter(SIZES) else "reserve_exhausted"
    snapshot(status)
    print("GYM_PREP", status, dict(counts), flush=True)
    return int(status != "ready")


if __name__ == "__main__":
    import fcntl
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["plan", "manifest", "prepare"])
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    opts = parser.parse_args()
    with (ROOT / "gym_plan.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if opts.action == "prepare":
            raise SystemExit(prepare(opts.workers))
        plan(opts.action == "manifest")
