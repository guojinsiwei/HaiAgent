"""Statically stage the 20 LongCLI cases on example-host from its existing official archive."""
from pathlib import Path, PurePosixPath
import hashlib
import json
import os
import re
import subprocess
import tarfile
import tempfile

import yaml

BASE = Path("/EXAMPLE_WORKSPACE")
ROOT = BASE / "main-full-env-20261226"
ARCHIVE = BASE / "dr-five25-20261219/longnew/official-complete.tgz"
ARCHIVE_SHA = "a682fd28fc16a2dcef6d3d43a6d48d32327e2d8a9fed59223cfca4018f1976c4"
COMMIT = "2015f37b5c458f2562354de6b415e9182c91af64"
PREFIX = f"longcli-bench-{COMMIT}/tasks_long_cli/"
IMAGES = {
    "base": ("delta-five-longcli:20261217-ready", "sha256:c6cb46287d05e5ff18acaded2ec4710cb4df86287ed9e93d8681fc54cbe1612a"),
    "xv6": ("dr-longcli-xv6:20261219", "sha256:696f61439ff0a27f131fc18767ca91ec5a57cb714261693b3f4996a7dc20e114"),
}
GROUPS = {
    "61810": "cow fs lock mmap net pgtbl syscall thread traps util",
    "ap1400_2": "hw26 hw35",
    "cmu15_445": "p0 p1 p2",
    "cs61_fa24": "ants cats hog hw08 scheme",
}
TASKS = {f"{group}_{suffix}" for group, labels in GROUPS.items() for suffix in labels.split()}
EXTRA = "terminal-bench_task"
REVIEWS = {
    "ap1400_2_hw26": "Upstream HW4/5 and HW2/6 instructions conflict. Retain in inventory for review.",
    "61810_net": "Requires an isolated runtime check of the unmodified network lab.",
    **{f"61810_{lab}": "Original starter failed P2P in earlier screening. Recheck in an isolated verifier."
       for lab in ("fs", "lock", "mmap")},
}

def check(ok, message):
    if not ok:
        raise RuntimeError(message)

def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def encoded(obj):
    return (json.dumps(obj, sort_keys=True, indent=2) + "\n").encode()

def emit(path, data, executable=False):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    check(not path.is_symlink(), str(path))
    mode = 0o700 if executable else 0o600
    if not path.exists():
        with path.open("xb") as f:
            f.write(data)
        path.chmod(mode)
    check(path.is_file() and path.read_bytes() == data and path.stat().st_mode & 0o777 == mode, str(path))

def validate(task, files, out):
    for name in ("Dockerfile", "task.yaml", "run-tests.sh", "INSTRUCTION.md", "tests/p2p.py",
                 "tests/f2p.py", "tests/score_utils.py"):
        check(name in files and files[name][0].strip(), f"incomplete {task} {name}")
    spec = yaml.safe_load(files["task.yaml"][0])
    check(spec["parser_results_f2p"] == "text" and spec["parser_results_p2p"] == "pytest", task)
    check(spec["instruction"].strip() and int(spec["max_test_timeout_sec"]) > 0, task)
    public = set()
    # Honor only upstream COPY roots. Never build or run any image.
    for line in files["Dockerfile"][0].decode().splitlines():
        if line.startswith("COPY "):
            _, src, dst = line.split()
            check(re.fullmatch(r"[\w.-]+", src) and src == dst.strip("./") and ".." not in src, task)
            check(src not in {"run-tests.sh", "tests", "Dockerfile", "task.yaml", "solution.sh",
                              "docker-compose.yaml", "EVO_TASK.md", "test_output"}, task)
            check(any(k.split("/")[0] == src for k in files), task)
            public.add(src)
    check("INSTRUCTION.md" in public and len(public) >= 2, task)
    b = out / "public" / task
    g = out / "grader" / task
    m = out / "metadata" / task
    for name, (data, executable) in files.items():
        if name.split("/")[0] in public:
            destination = b
        elif name.startswith("tests/") or name == "run-tests.sh":
            destination = g
        else:
            destination = m
        emit(destination / name, data, executable)
    emit(b / "EVO_TASK.md", spec["instruction"].encode())
    for name in ("tests", "solution.sh", "run-tests.sh", "task.yaml", "test_output"):
        check(not (b / name).exists(), task)
    tag, image = IMAGES["xv6" if task.startswith("61810_") else "base"]
    return {"id": "longcli:" + task, "benchmark": "longcli", "task": task, "image_id": image,
            "image_tag": tag, "revision": COMMIT, "workdir": "/app", "static_verified": True,
            "grade_timeout": int(spec["max_test_timeout_sec"]), "public": "public/" + task,
            "grader": "grader/" + task, "review": REVIEWS.get(task)}

def main():
    os.umask(0o077)
    check(Path(__file__).resolve().parent == ROOT and not ROOT.is_symlink(), "example-host only")
    for tag, expected in IMAGES.values():
        image = subprocess.check_output(["docker", "image", "inspect", "--format", "{{.Id}}", tag],
                                        timeout=20, text=True).strip()
        check(image == expected, "changed local image " + tag)
    check(sha(ARCHIVE) == ARCHIVE_SHA, "archive SHA")
    target = ROOT / "longcli"
    check(not target.is_symlink(), "destination link")
    out = target if target.exists() else Path(tempfile.mkdtemp(prefix=".longcli-stage-", dir=ROOT))
    check(out.is_dir() and not any(x.is_symlink() for x in out.rglob("*")), "unsafe destination")
    rows, seen, ignored, specs = [], set(), set(), set()
    current, files = None, {}
    with tarfile.open(ARCHIVE, "r|gz") as archive:
        for member in archive:
            if not member.name.startswith(PREFIX) or member.isdir():
                continue
            task, sep, name = member.name.removeprefix(PREFIX).partition("/")
            if not sep:
                continue
            if name == "task.yaml":
                specs.add(task)
            if task == EXTRA:
                continue
            check(task in TASKS and member.isfile(), member.name)
            p = PurePosixPath(name)
            check(not p.is_absolute() and str(p) == name and ".." not in p.parts and "\\" not in name, name)
            if name == "solution.sh":
                ignored.add(task)
                continue
            check(not any(t == ".git" or t.lower().startswith("solution") for t in p.parts), name)
            if current != task:
                check(task not in seen, "archive grouped by task expected")
                if current is not None:
                    rows.append(validate(current, files, out))
                current, files = task, {}
                seen.add(task)
            check(name not in files, member.name)
            files[name] = (archive.extractfile(member).read(), bool(member.mode & 0o111))
        check(archive.pax_headers["comment"] == COMMIT, "revision")
    check(specs == TASKS | {EXTRA} and ignored == seen == TASKS and len(TASKS) == 20, "coverage")
    rows.append(validate(current, files, out))
    check(sha(ARCHIVE) == ARCHIVE_SHA, "archive changed during read")
    emit(out / "scope.json", encoded({
        "paper_count": 20, "official_archive_sha256": ARCHIVE_SHA, "revision": COMMIT,
        "historical_roster": "projects/longcli-hld-full20-20261022/protocol.json",
        "additional_directory": EXTRA,
        "additional_directory_note": "This directory includes its own task and tests but is outside the historical 20. Review separately before changing the denominator.",
        "isolation": "Copy only public/<task> to a fresh solve directory. Grade a separate copy after solver exit with grader/<task>/tests and run-tests.sh mounted read-only.",
        "review": REVIEWS, "model_requests": 0, "image_pulls": 0,
        "static_only": True, "solutions_staged": 0, "docker_runs": 0,
    }))
    emit(out / "tasks.json", encoded(sorted(rows, key=lambda row: row["task"])))
    pins = {str(p.relative_to(out)): sha(p) for p in out.rglob("*") if p.is_file() and p != out/"hashes.json"}
    emit(out / "hashes.json", encoded(pins))
    if out != target:
        check(not target.exists(), "concurrent publisher")
        out.rename(target)
    print("LongCLI static", len(rows), "files", len(pins), "tasks_sha256", sha(target / "tasks.json"))

if __name__ == "__main__":
    main()
