"""Replay-safe scheduler adapter for the second transport release.

The original campaign lock is required.  Run precheck before supervise, which
itself reuses the complete physical-request ledger and skips all official scores.
A slot may contain the initial attempts, first release and second release, in
that order.  The attempt directory number is global, the retry count is per release.
"""
from collections import Counter
from hashlib import sha256
import time


LEGACY = '070209b83f760b5c4f40cd4130d38551ea04444bd34b7a9fc2ca2076cfbc9c26'
LIMIT = 2


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _identity(plan, point, job):
    pid, rep, arm = job
    _check(type(rep) is int and rep >= 0 and arm in plan['arms'] and pid == point['id'],
           'invalid rollout job')
    return dict(plan=plan['id'], task=point['task'], point=pid, arm=arm, repeat=rep)


def _record(runner, path, expected):
    _check(path.is_file() and not path.is_symlink(), f'missing or unsafe record {path}')
    rec = runner.read(path)
    _check(isinstance(rec, dict) and all(type(rec.get(k)) is type(v) and rec[k] == v
                                        for k, v in expected.items()), f'identity mismatch {path}')
    return rec


def _release(repair_id):
    _check(isinstance(repair_id, str) and repair_id.strip() and repair_id != LEGACY,
           'missing or reused release ID')


def _inspect(runner, job, identity, repair_id):
    base = runner.parent(job)
    dirs = sorted(base.glob('attempt-*'))
    prior = current = 0
    for n, d in enumerate(dirs, 1):
        _check(d.name == f'attempt-{n:02d}' and d.is_dir() and not d.is_symlink(),
               f'unexpected attempt sequence {d}')
        _record(runner, d / 'started.json', identity)
        for name in ('repair.json', 'solved.json', 'failed.json', 'official.json', 'grade-error.json'):
            _check(not (d / name).is_symlink(), f'unsafe record {d / name}')
        if (d / 'repair.json').exists():
            marker = _record(runner, d / 'repair.json', dict(**identity, attempt=n))
            if marker.get('repair_id') == LEGACY:
                _check(current == 0, f'first release after second release {d}')
                prior += 1
                serial = prior
            else:
                _check(marker.get('repair_id') == repair_id, f'unknown release {d}')
                current += 1
                serial = current
            _check(serial <= LIMIT and type(marker.get('repair_attempt')) is int
                   and marker['repair_attempt'] == serial, f'bad retry count {d}')
        else:
            _check(n <= LIMIT and prior == current == 0, f'unmarked extra attempt {d}')

        grade, solved, failed = (d / name for name in ('official.json', 'solved.json', 'failed.json'))
        if failed.exists():
            failure = _record(runner, failed, {})
            _check((failure.get('error') or failure.get('kind')) and not grade.exists()
                   and not solved.exists() and not (d / 'grade-error.json').exists(),
                   f'conflicting or empty failure {d}')
            continue
        _check(n == len(dirs), f'attempt after unresolved or finished job {d}')
        if grade.exists():
            result = _record(runner, grade, identity)
            _check(result.get('status') == 'graded' and type(result.get('score')) is int
                   and result['score'] in (0, 1), f'invalid grade {d}')
            return 'scored', n, current, prior, result['score']
        _check(solved.exists(), f'unresolved attempt {d}')
        rec = _record(runner, solved, identity)
        patch = d / 'workspace.diff'
        _check(patch.is_file() and not patch.is_symlink()
               and sha256(patch.read_bytes()).hexdigest() == rec.get('patch_sha'),
               f'patch mismatch {d}')
        return 'grade_only', n, current, prior, rec
    status = 'exhausted' if current >= LIMIT else 'retry' if dirs else 'fresh'
    return status, len(dirs), current, prior, None


def precheck(runner, plan, repair_id):
    """Read-only validation of every slot, including already-graded slots."""
    _release(repair_id)
    points = {p['id']: p for p in plan['points']}
    _check(len(points) == len(plan['points']), 'duplicate point')
    counts = Counter(total=len(plan['jobs']), scored=0, grade_only=0, retry=0,
                     fresh=0, exhausted=0, attempts=0, repair_attempts=0, legacy_repair_attempts=0)
    seen = set()
    for job in plan['jobs']:
        base = runner.parent(job)
        _check(base not in seen and job[0] in points, 'duplicate or foreign job')
        seen.add(base)
        identity = _identity(plan, points[job[0]], job)
        state, n, current, prior, _ = _inspect(runner, job, identity, repair_id)
        counts[state] += 1
        counts['attempts'] += n
        counts['repair_attempts'] += current
        counts['legacy_repair_attempts'] += prior
    for d in (runner.B / 'runs').glob('*/*/*/attempt-*'):
        _check(d.parent in seen, f'attempt outside design {d}')
    return dict(counts)


def create_launch(runner, original_plan_id, repair_id):
    _release(repair_id)
    _check(original_plan_id, 'missing campaign ID')

    def launch(job, plan, points, mem):
        _check(plan['id'] == original_plan_id and list(job) in plan['jobs'], 'design mismatch')
        pid, rep, arm = job
        point = points[pid]
        identity = _identity(plan, point, job)
        while True:
            state, n, current, _, data = _inspect(runner, job, identity, repair_id)
            if state == 'scored':
                return data
            if runner.api.held():
                raise runner.Fault('paused')
            if state == 'grade_only':
                return runner.grade_one(runner.parent(job) / f'attempt-{n:02d}', data)
            if state == 'exhausted':
                raise runner.Fault('repair attempts exhausted')
            d = runner.parent(job) / f'attempt-{n+1:02d}'
            marker = dict(**identity, attempt=n+1, repair_attempt=current+1,
                          repair_id=repair_id, at=runner.now())

            def mark():
                _record(runner, d / 'started.json', identity)
                p = d / 'repair.json'
                if p.exists() or p.is_symlink():
                    _record(runner, p, marker)
                else:
                    runner.save(p, marker)

            def client(*args, **kwargs):
                mark()
                return runner.api.Client(*args, **kwargs)

            try:
                rec = runner.run_one(d, runner.B / 'points' / pid, point, arm, rep, plan,
                                     mem[point['task']] if arm == 'rb' else '', client)
            except Exception as exc:
                if (not d.is_dir() or isinstance(exc, FileExistsError) or
                        any((d / f).exists() for f in ('solved.json', 'official.json', 'failed.json'))):
                    raise
                mark()
                runner.save(d / 'failed.json', dict(at=runner.now(), kind=type(exc).__name__,
                                                    error=runner.redact(exc)))
                if (current + 1 >= LIMIT or runner.api.held() or
                        not isinstance(exc, (runner.Fault, TimeoutError, ConnectionError))):
                    raise
                time.sleep(12)
                continue
            mark()
            # A grader failure must leave the original patch available for regrading.
            return runner.grade_one(d, rec)

    return launch
