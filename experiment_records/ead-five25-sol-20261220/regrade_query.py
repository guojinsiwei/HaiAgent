"""One-off offline TB2.1 verifier replay for the original EAD query-optimize solution."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import traceback

BASE = Path('/mnt/data3/surf3')
ROOT = BASE / 'ead-v4-dsh-deepseek-25-20261220'
DEST = ROOT / 'recovery-20261221/regrade'
RUN = ROOT / 'runs/cf0ebd5c92e6cf427bdccb87985fc53a8aaeb6d236fbea880012fff429e6e33f'
TASK = 'tb21:query-optimize'
V = (BASE / 'dv4-original-25-20261219/live').resolve()
Q = BASE / 'dv5-pair25-20261219'
NEW_TIMEOUT = 10800
FILES = {
    'EVO_TASK.md': '473e12d320d2732f679fb631c2a4dab4a01deea6775686718ae0c417b8a39447',
    'my-sql-query.sql': '43382792f0f438625d643e34abe144febd5669518f4ab1ab550a15c6d9314a21',
    'oewn.sqlite': '89eab7555b6b86a74b8e0ee5a7db7beec0b2575a45cd2b22fe132eae79f5ad5a',
    'sol.sql': '6a5709cd5fac07efebb17f1f7f86529ae9b6d5fa6a23b6c631f638de1981620b',
}


def now():
    return datetime.now(timezone.utc).isoformat()


def check(condition, why):
    if not condition:
        raise RuntimeError(why)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def receipt(filename, data):
    path = DEST / filename
    tmp = path.with_suffix('.json.part')
    with tmp.open('x') as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.link(tmp, path)
    tmp.unlink()


def verify_files(path):
    check(path.resolve() == path and {f.name for f in path.iterdir()} == set(FILES), path)
    for name, digest in FILES.items():
        f = path / name
        check(not f.is_symlink() and f.is_file() and sha(f) == digest, name)


def main():
    pins = {
        ROOT / 'campaign.json': 'd9313cccccb8145c3e772e6fdea3c75f8c211bee4365f2d3c60bdb6210da1e42',
        RUN / 'outcome.json': '2a30b95c5bd862f3f1ab6f4388d78ae895b837f081bcda2e9e8ce60556d698f8',
        Q / 'tbnew/adapter.py': 'af34565bffa593998b6feebc7f9ab6dba9df32e698a2b9ce83f4a10d8f16dd69',
        V / 'delta2_evo/datasets/host.py': '5352512c4ba08e02338f7b2057e785c3ebb3a6de0ecec29d4e7bb7b7fa939d34',
    }
    for p, expected in pins.items():
        check(sha(p) == expected, p)
    campaign = json.loads((ROOT / 'campaign.json').read_bytes())
    job, original, identity = [json.loads((RUN / n).read_bytes())
                               for n in ('job.json','outcome.json','audit/identity.json')]
    for record in (job, original, identity):
        check(record['arm'] == 'ead' and record['task'] == TASK
              and record['experiment'] == campaign['experiment'], 'wrong solve')
    check(job['phase'] == 'official' and job['id'] == original['id'] == RUN.name
          and original['status'] == 'engineering' and original['error'] == 'verifier exit 124'
          and (RUN / 'solver-end.json').exists() and not (RUN / 'audit/official.json').exists(),
          'not an unscored verifier timeout')
    sys.path[:0] = [str(V), str(Q)]
    from tbnew import adapter
    check(Path(adapter.__file__) == Q / 'tbnew/adapter.py', 'adapter')
    tb = adapter._tb
    row, = [r for r in campaign['plan']['rows'] if r['id'] == TASK]
    check(row == tb._row('tb21','query-optimize') and row['grade_timeout'] == 1800,
          'original image, environment or tests changed')
    task = tb.TB / 'query-optimize'
    original_work = RUN / 'scratch/work'
    verify_files(original_work)
    verify_files(RUN / 'scratch/grade')
    work = DEST / 'grade'
    logs = DEST / 'verifier'
    logs.mkdir()
    shutil.copytree(original_work, work, symlinks=True)
    verify_files(work)
    evidence = {str(p): sha(p) for p in [*pins, Path(__file__), Path(tb.__file__),
                *(RUN / name for name in ('job.json','solver-end.json','audit/identity.json',
                                          'audit/grading.log','audit/dsh.jsonl')),
                task / 'tests/test.sh',task / 'tests/test_outputs.py',task / 'tests/golden.sql']}
    receipt('started.json', dict(started=now(), pid=os.getpid(), arm='ead', id=TASK,
            experiment=campaign['experiment'], original_path=str(RUN), job_id=RUN.name,
            scoring_only=True, original_row=row, override={'grade_timeout':NEW_TIMEOUT},
            original_sha256=evidence, work_sha256=FILES))
    result = tb._grade(dict(row, grade_timeout=NEW_TIMEOUT), task, work, logs)
    summary = result['tests']
    check(summary['tests'] == 6 and summary['passed'] + summary['failed'] == 6,
          'incomplete verifier')
    check(all(sha(p) == d for p,d in pins.items()), 'changed inputs')
    verify_files(original_work)
    verify_files(RUN / 'scratch/grade')
    receipt('benchmark-receipt.json', dict(result, id=TASK, job_id=RUN.name, finished=now(),
            grade_timeout=NEW_TIMEOUT, revision=row['revision'], image_id=row['image_id'],
            source_sha=row['source_sha'], audit_sha256={str(p.relative_to(DEST)):sha(p)
              for p in (logs / 'ctrf.json', logs / 'reward.txt', DEST / 'grading.log', DEST / 'started.json')}))
    receipt('official.json', dict(id=TASK, score=result['score']))
    print(now(), result)


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    os.umask(0o077)
    check(Path(__file__).resolve() == DEST / 'regrade_query.py', 'unexpected path')
    with (DEST / 'exclusive.pid').open('x') as file:
        print(os.getpid(), file=file)
    try:
        main()
    except Exception:
        receipt('error.json', dict(time=now(), error=traceback.format_exc()))
        raise
