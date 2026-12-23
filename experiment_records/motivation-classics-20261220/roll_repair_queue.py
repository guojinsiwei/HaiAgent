"""Maintenance adapter for roll_run. The caller must own campaign.lock.

Call precheck(runner, plan) before supervise() since it skips jobs with a grade.
Leave the original design, supervisor, budget ledger and run_one untouched.
"""
from collections import Counter
from hashlib import sha256
import time


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _identity(plan, point, job):
    pid, rep, arm = job
    _check(type(rep) is int and rep >= 0 and arm in plan["arms"]
           and pid == point["id"], "invalid rollout job")
    return dict(plan=plan["id"], task=point["task"], point=pid, arm=arm, repeat=rep)


def _record(runner, path, expected):
    _check(path.is_file() and not path.is_symlink(), f"missing or unsafe record {path}")
    obj = runner.read(path)
    _check(isinstance(obj, dict) and all(obj.get(k) == v and type(obj.get(k)) is type(v)
                                        for k, v in expected.items()), f"identity mismatch {path}")
    return obj


def _inspect(runner, job, identity):
    """A job comprises zero or more explicit failures followed by at most one result."""
    base = runner.parent(job)
    folders = sorted(base.glob("attempt-*"))
    repairs = 0
    for n, d in enumerate(folders, 1):
        _check(d.name == f"attempt-{n:02d}" and d.is_dir() and not d.is_symlink(),
               f"unexpected attempt sequence {d}")
        _record(runner, d / "started.json", identity)
        if (d / "repair.json").exists():
            repairs += 1
            marker = _record(runner, d / "repair.json",
                             dict(**identity, attempt=n, repair_attempt=repairs))
            _check(repairs <= 2 and marker.get("repair_id"), f"invalid repair marker {d}")
        else:
            _check(n <= 2 and not repairs, f"unmarked extra attempt {d}")
        grade = d / "official.json"
        solved = d / "solved.json"
        failed = d / "failed.json"
        if failed.exists():
            failure = _record(runner, failed, {})
            _check((failure.get("error") or failure.get("kind")) and not grade.exists()
                   and not solved.exists() and not (d / "grade-error.json").exists(),
                   f"conflicting or empty failure {d}")
            continue
        _check(n == len(folders), f"attempt after unresolved or finished job {d}")
        if grade.exists():
            result = _record(runner, grade, identity)
            _check(result.get("status") == "graded" and type(result.get("score")) is int
                   and result["score"] in (0, 1), f"invalid grade {d}")
            return "scored", n, repairs, result["score"]
        _check(solved.exists(), f"unresolved attempt {d}")
        rec = _record(runner, solved, identity)
        patch = d / "workspace.diff"
        _check(patch.is_file() and not patch.is_symlink()
               and sha256(patch.read_bytes()).hexdigest() == rec.get("patch_sha"),
               f"patch mismatch {d}")
        return "grade_only", n, repairs, rec
    state = "exhausted" if repairs == 2 else "retry" if folders else "fresh"
    return state, len(folders), repairs, None


def precheck(runner, plan):
    """Read-only. Reject foreign jobs and ambiguous attempts before dispatching any."""
    points = {p["id"]: p for p in plan["points"]}
    _check(len(points) == len(plan["points"]), "duplicate point")
    counts = Counter(total=len(plan["jobs"]), scored=0, grade_only=0, retry=0,
                     fresh=0, exhausted=0, attempts=0, repair_attempts=0)
    seen = set()
    for job in plan["jobs"]:
        base = runner.parent(job)
        _check(base not in seen and job[0] in points, "duplicate or foreign job")
        seen.add(base)
        identity = _identity(plan, points[job[0]], job)
        state, n, repairs, _ = _inspect(runner, job, identity)
        counts[state] += 1
        counts["attempts"] += n
        counts["repair_attempts"] += repairs
    for d in (runner.B / "runs").glob("*/*/*/attempt-*"):
        _check(d.parent in seen, f"attempt outside design {d}")
    return dict(counts)


def create_launch(runner, original_plan_id, repair_id):
    """Replace runner.launch. Every fresh fork receives the original limits and seed."""
    _check(original_plan_id and repair_id, "missing campaign or repair ID")

    def launch(j, plan, points, mem):
        _check(plan["id"] == original_plan_id and list(j) in plan["jobs"], "design mismatch")
        pid, rep, arm = j
        point = points[pid]
        identity = _identity(plan, point, j)
        while True:
            state, n, repairs, data = _inspect(runner, j, identity)
            if state == "scored":
                return data
            if runner.api.held():
                raise runner.Fault("paused")
            if state == "grade_only":
                return runner.grade_one(runner.parent(j) / f"attempt-{n:02d}", data)
            if state == "exhausted":
                raise runner.Fault("repair attempts exhausted")
            d = runner.parent(j) / f"attempt-{n+1:02d}"
            marker = dict(**identity, attempt=n + 1, repair_attempt=repairs + 1,
                          repair_id=repair_id, at=runner.now())

            # run_one owns mkdir and started.json. Tag this fork before the first
            # model call, including attempts which fail during sandbox creation.
            def mark():
                _record(runner, d / "started.json", identity)
                if not (d / "repair.json").exists():
                    runner.save(d / "repair.json", marker)
                else:
                    _record(runner, d / "repair.json", marker)

            def client(*args, **kwargs):
                mark()
                return runner.api.Client(*args, **kwargs)

            try:
                rec = runner.run_one(d, runner.B / "points" / pid, point, arm, rep, plan,
                                     mem[point["task"]] if arm == "rb" else "", client)
            except Exception as exc:
                if (not d.is_dir() or isinstance(exc, FileExistsError) or
                        any((d / f).exists() for f in ("solved.json", "official.json", "failed.json"))):
                    raise
                mark()
                runner.save(d / "failed.json", dict(at=runner.now(), kind=type(exc).__name__,
                                                    error=runner.redact(exc)))
                if (repairs or runner.api.held() or
                        not isinstance(exc, (runner.Fault, TimeoutError, ConnectionError))):
                    raise
                time.sleep(12)
                continue
            mark()
            # Grader exceptions must leave a solved attempt, never a solver failure.
            return runner.grade_one(d, rec)

    return launch
