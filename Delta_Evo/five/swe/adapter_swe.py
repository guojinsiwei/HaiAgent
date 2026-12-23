"""Frozen SWE-Verified and SWE-bench Pro V2. Only public task data enters solve."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import uuid

from delta2_evo.datasets.host import bind, image_id, invoke, isolated


HERE = Path(__file__).resolve().parent
SV = HERE.parents[1] / "swev-delta-r52-20261215"
VERIFIED = ("pydata__xarray-7229", "pytest-dev__pytest-10081",
            "pylint-dev__pylint-4970", "sympy__sympy-13757",
            "pytest-dev__pytest-7205", "pydata__xarray-3095")
PRO_IMAGE = "ghcr.io/scaleapi/swe-bench_pro-v2:"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def ensure(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def verified_module():
    for rel, locked in {
        "env_pair.py": "e98f9d7f4de5d0bbf123fa6ac82458b1de6879f2399ad3cec0d4d35a1049fc79",
        "environments.json": "be5bad97899a9ffd617348563538998de21c0b4a138872868fc47b1fdfd3a66c",
        "hashes.json": "a1e57a031829211dc41cf3c0d12be5c2c57d21d8493965bb7f9ce4fc4e25834f",
        "../tb2-harbor-swe-verified-35-surf-gpt-03-1208-align1208/surf3_sidecar.py":
            "2075a2439c2990cec097eee71c2259b2ec8a3fe8dcdbf7965f922f8b29413a20"
    }.items():
        ensure(sha(SV / rel) == locked, "Verified grader changed " + rel)
    spec = importlib.util.spec_from_file_location("five_sv_grader", SV / "env_pair.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _verified(task):
    mod = verified_module()
    meta, = (r for r in read(SV / "environments.json") if r["task"] == task)
    ensure(meta == mod.materialize(meta) == read(SV / "baseline" / task / "ok.json"),
           "Verified assets changed")
    return mod, meta


def _row(bench, task, image, workdir, files):
    group = task.removeprefix("instance_").split("__")[0]
    return dict(id=f"{bench}:{task}", benchmark=bench, task=task, group=f"{bench}:{group}",
                workdir=workdir, image_id=image, split="validation",
                materials=hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest())


def _pro(task):
    files = read(HERE / "pro-files.json")[task]
    base = HERE / "tasks" / task
    ensure(re.fullmatch(r"instance_[a-zA-Z0-9_-]+", task), "invalid Pro ID")
    for name, locked in files.items():
        f = base / name
        ensure(f.resolve() == f.absolute() and sha(f) == locked, "Pro drift " + name)
    ensure((base / "environment/Dockerfile").read_text().strip() == "FROM " + PRO_IMAGE + task,
           "non-standard Pro image")
    return base, files


def one(benchmark, task):
    if benchmark == "sweverified" and task in VERIFIED:
        _, meta = _verified(task)
        return _row(benchmark, task, meta["image"], "/testbed", meta["files"])
    if benchmark == "swepro":
        _, files = _pro(task)
        return _row(benchmark, task, image_id(PRO_IMAGE + task), "/app", files)
    raise ValueError("unregistered SWE task")


def catalog(benchmark=None):
    if benchmark is None:
        return catalog("sweverified") + catalog("swepro")
    tasks = {"sweverified": VERIFIED,
             "swepro": tuple(read(HERE / "pro-files.json")) if benchmark == "swepro" else ()}
    ensure(len(tasks[benchmark]) == 6, "expected 6 paired tasks")
    return [one(benchmark, t) for t in tasks[benchmark]]


def _container(row, args, body, timeout=350):
    name = "five-swe-" + uuid.uuid4().hex[:16]
    cmd = ["docker", "run", "--pull", "never", "--rm", "--init", "--name", name,
           "--network", "none", "--memory", "6g", "--cpus", "2",
           "--security-opt", "no-new-privileges", *args, "--entrypoint", "/bin/bash",
           row["image_id"], "-euc", body, "swe", row["workdir"]]
    try:
        return subprocess.run(cmd, timeout=timeout, capture_output=True)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "stop", "-t", "5", name], capture_output=True, timeout=30)
        raise


def prepare(row, root, audit):
    """Retain installed metadata, reveal a synthetic one-commit repository to the solver."""
    task = row["task"]
    if row["benchmark"] == "sweverified":
        mod, meta = _verified(task)
        src = mod.public(meta)
    else:
        src, _ = _pro(task)
    work, ref = root / "work", root / "ref"
    work.mkdir()
    ref.mkdir()
    body = r"""
        set -o pipefail
        export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/tmp/clean.gitconfig
        git config --global --add safe.directory "$1"
        cd "$1"
        git rev-parse HEAD
        git diff --quiet HEAD -- .
        git ls-files -z >/tmp/original
        tar --exclude='./.git' --exclude='__pycache__' --exclude='*.pyc' -cf - . | tar --no-same-owner -xf - -C /work
        cd /work
        git init -q
        xargs -0 git --literal-pathspecs add -f -- </tmp/original
        export GIT_AUTHOR_DATE=2000-01-01T00:00:00Z GIT_COMMITTER_DATE=2000-01-01T00:00:00Z
        git -c user.name=Experiment -c user.email=runner@example.invalid commit -qm base
        git rev-parse HEAD^{tree}
        git -C "$1" rev-parse HEAD^{tree}
        cp -r .git /ref/index
    """
    p = _container(row, [*isolated(), *bind(work, "/work", False), *bind(ref, "/ref", False)], body)
    (audit / "prepare.log").write_bytes(p.stdout + p.stderr)
    hashes = re.findall(rb"^[a-f0-9]{40}$", p.stdout, re.M)
    ensure(p.returncode == 0 and len(hashes) == 3 and hashes[1] == hashes[2],
           "public repository mismatch, see prepare.log")
    with (work / "EVO_TASK.md").open("xb") as f:
        f.write((src / "instruction.md").read_bytes())
    data = dict(image=row["image_id"], commit=hashes[0].decode(), tree=hashes[1].decode(),
                task=sha(work / "EVO_TASK.md"))
    if row["benchmark"] == "sweverified":
        ensure(data == read(SV / "prep" / task / "ok.json"), "Verified checkout drift")
    write(audit / "checkout.json", data)
    return ["--network", "none", *bind(work, row["workdir"], False),
            *bind(ref / "index", "/opt/evo-base")]


def extract(row, root, audit):
    body = r"""
        cd /work
        export GIT_DIR=/ref/index GIT_WORK_TREE=/work GIT_CONFIG_NOSYSTEM=1
        git -c core.hooksPath=/dev/null add -A -- . ':!EVO_TASK.md'
        git diff --cached --binary --no-ext-diff --no-textconv HEAD
    """
    p = _container(row, [*isolated(), *bind(root / "work", "/work"),
                          *bind(root / "ref", "/ref", False)], body)
    (audit / "extract.log").write_bytes(p.stderr)
    ensure(p.returncode == 0, "patch extraction failed")
    patch = audit / "model.patch"
    with patch.open("xb") as f:
        f.write(p.stdout)
    return patch


def grade_pro(row, root, patch):
    src, _ = _pro(row["task"])
    logs = root / "verifier"
    logs.mkdir()
    body = r"""
        cd "$1"
        if [ -s /tmp/replay.patch ]; then
            git apply --verbose /tmp/replay.patch || git apply --3way /tmp/replay.patch || patch --fuzz=3 -p1 -i /tmp/replay.patch
        fi
        exec /bin/bash /tests/test.sh
    """
    p = _container(row, ["--pids-limit", "512", *bind(src / "tests", "/tests"),
                        *bind(logs, "/logs/verifier", False), *bind(patch, "/tmp/replay.patch")],
                   body, timeout=3000)
    (root / "test-stdout.txt").write_bytes(p.stdout + p.stderr)
    report = read(logs / "output.json")
    score = (logs / "reward.txt").read_text().strip()
    ensure(score in ("0", "1") and p.returncode == 1 - int(score), "Pro reward mismatch")
    ensure(report["tests"] and any(t["status"] in ("PASSED", "FAILED") for t in report["tests"]),
           "Pro returned no executed tests")
    result = dict(id=row["task"], score=int(score), image=row["image_id"],
                  tests=len(report["tests"]), report=sha(logs / "output.json"))
    write(root / "official.json", result)
    return result


def evaluate(row, job, audit, scratch, solve):
    ensure(job["task"] == row["id"] and job["benchmark"] == row["benchmark"]
           and row == one(row["benchmark"], row["task"]), "SWE task or image drift")
    root, audit = Path(scratch).resolve(), Path(audit).resolve()
    root.mkdir(parents=True, exist_ok=True)
    audit.mkdir(parents=True, exist_ok=True)
    args = prepare(row, root, audit)
    invoke(solve, job, row["image_id"], args, row["workdir"])
    patch = extract(row, root, audit)
    grade = audit / "swe-grade"
    grade.mkdir()
    if row["benchmark"] == "sweverified":
        mod, meta = _verified(row["task"])
        result = mod.grade(meta, grade, patch)
    else:
        result = grade_pro(row, grade, patch)
    return dict(result, id=row["id"], patch_sha256=sha(patch))
