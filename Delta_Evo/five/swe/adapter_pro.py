"""Pro V2 checkout preserving the public tree's gitlinks without exposing source history."""
from pathlib import Path
import re

if __package__:
    from . import adapter_swe as base
else:
    import adapter_swe as base

from delta2_evo.datasets.host import invoke, isolated, bind

ensure = base.ensure
HERE = base.HERE
write = base.write
one = base.one
_pro = base._pro


def catalog(benchmark="swepro"):
    ensure(benchmark in ("swepro", None), "expected SWE-bench Pro V2")
    return base.catalog("swepro")


def grade_pro(row, root, patch):
    # This task requires a renamed public class. Before the change the official
    # suite cannot collect tests. Preserve its 0 only for that exact import failure.
    if not row["task"].startswith("instance_internetarchive__openlibrary-123e6e5e1c85b9c07d1e98f70bfc480bc8016890-"):
        return base.grade_pro(row, root, patch)
    src, _ = _pro(row["task"])
    logs = root / "verifier"
    logs.mkdir()
    body = r"""
        cd "$1"
        if [ -s /tmp/replay.patch ]; then
            git apply --verbose /tmp/replay.patch || git apply --3way /tmp/replay.patch || patch --fuzz=3 -p1 -i /tmp/replay.patch
        fi
        mkdir -p /logs/verifier
        rc=0
        /bin/bash /tests/test.sh || rc=$?
        cat /logs/verifier/run-script-stdout.txt
        exit "$rc"
    """
    p = base._container(row, ["--pids-limit", "512", *bind(src / "tests", "/tests"),
                        *bind(logs, "/logs/verifier", False), *bind(patch, "/tmp/replay.patch")],
                        body, timeout=3000)
    (root / "test-stdout.txt").write_bytes(p.stdout + p.stderr)
    tests = base.read(logs / "output.json")["tests"]
    score = (logs / "reward.txt").read_text().strip()
    ensure(score in ("0", "1") and p.returncode == 1 - int(score), "Pro reward mismatch")
    missing_class = (not tests and score == "0" and
                     b"ImportError: cannot import name 'PrioritizedIdentifier' from 'scripts.affiliate_server' (/app/scripts/affiliate_server.py)" in p.stdout
                     and b"ERROR scripts/tests/test_affiliate_server.py" in p.stdout)
    ensure(missing_class or any(t["status"] in ("PASSED", "FAILED") for t in tests),
           "Pro returned no executed tests and no recognized task failure")
    result = dict(id=row["task"], score=int(score), image=row["image_id"], tests=len(tests),
                  missing_required_class=missing_class, report=base.sha(logs / "output.json"))
    write(root / "official.json", result)
    return result


def prepare(row, root, audit):
    src, _ = _pro(row["task"])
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
        tree=$(git rev-parse 'HEAD^{tree}')
        tar --exclude='.git' --exclude='__pycache__' --exclude='*.pyc' -cf - . | tar --no-same-owner -xf - -C /work
        git -C /work init -q
        git rev-list --objects --no-object-names "$tree" | git pack-objects --stdout | git -C /work unpack-objects -q
        cd /work
        git read-tree "$tree"
        export GIT_AUTHOR_DATE=2000-01-01T00:00:00Z GIT_COMMITTER_DATE=2000-01-01T00:00:00Z
        base=$(git -c user.name=Experiment -c user.email=runner@example.invalid commit-tree "$tree" -m base)
        git update-ref HEAD "$base"
        git diff --quiet HEAD -- .
        test "$(git rev-list --count HEAD)" = 1
        git rev-parse 'HEAD^{tree}'
        echo "$tree"
        cp -r .git /ref/index
    """
    p = base._container(row, [*isolated(), *bind(work, "/work", False),
                               *bind(ref, "/ref", False)], body)
    (audit / "prepare.log").write_bytes(p.stdout + p.stderr)
    hashes = re.findall(rb"^[a-f0-9]{40}$", p.stdout, re.M)
    ensure(p.returncode == 0 and len(hashes) == 3 and hashes[1] == hashes[2],
           "Pro repository or tree mismatch, see prepare.log")
    with (work / "EVO_TASK.md").open("xb") as f:
        f.write((src / "instruction.md").read_bytes())
    write(audit / "checkout.json", dict(image=row["image_id"], commit=hashes[0].decode(),
          tree=hashes[1].decode(), task=base.sha(work / "EVO_TASK.md")))
    return ["--network", "none", "--cpus", "1", "--memory", "4g",
            *bind(work, row["workdir"], False), *bind(ref / "index", "/opt/evo-base")]


def evaluate(row, job, audit, scratch, solve):
    ensure(job["task"] == row["id"] and job["benchmark"] == row["benchmark"] == "swepro"
           and row == one("swepro", row["task"]), "Pro task or image drift")
    root, audit = Path(scratch).resolve(), Path(audit).resolve()
    root.mkdir(parents=True, exist_ok=True)
    audit.mkdir(parents=True, exist_ok=True)
    args = prepare(row, root, audit)
    invoke(solve, job, row["image_id"], args, row["workdir"])
    patch = base.extract(row, root, audit)
    grade = audit / "swe-grade"
    grade.mkdir()
    result = grade_pro(row, grade, patch)
    return dict(result, id=row["id"], patch_sha256=base.sha(patch))
