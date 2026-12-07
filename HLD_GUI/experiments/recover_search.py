"""Explicit receipt replay for a known pre-release candidate dependency failure.

Replay reconstructs the search before the failed iteration without reissuing
paid callbacks. A code migration appends to the same Study and retains all costs.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import time

from hld_gui import Bundle, Study
from hld_gui.schema import validate_dependencies
from train_osworld import run, source_digest, write


def recover(root, lock):
    root = Path(root).resolve()
    study = Study(root / 'study')
    out = root / 'run-001'
    if any((p/'USER-STOP').exists() for p in (root, out, study.root, *root.parents)):
        raise RuntimeError('User stopped experiment')
    start = json.loads((root/'STARTED.json').read_text())
    pid = start['pid']
    if Path(f'/proc/{pid}/cmdline').exists() and Path(f'/proc/{pid}/cmdline').read_bytes():
        raise RuntimeError('Original controller still exists')
    state = study.snapshot()
    if state['phase'] != 'trained':
        raise RuntimeError('Recovery requires an archived failed search')
    events = [json.loads(line) for line in (out/'search/events.jsonl').read_text().splitlines()]
    records = [json.loads(line) for line in (out/'evaluations.jsonl').read_text().splitlines()]
    failed = [r for r in records if r['evaluation']['status'] != 'complete']
    if len(failed) != 1 or failed[0]['evaluation']['error'] != 'missing_input':
        raise ValueError('Only the audited missing_input failure is supported')
    cleanup = json.loads((Path(failed[0]['path'])/'cleanup.json').read_text())
    if not cleanup.get('cleaned'):
        raise RuntimeError('Unverified failed environment cleanup')
    proposals = [e for e in events if e['kind']=='proposal']
    if len(proposals) != 1:
        raise ValueError('Replay supports the first failed proposal only')
    try:
        validate_dependencies(Bundle.from_dict(proposals[0]['candidate']))
    except ValueError:
        pass
    else:
        raise ValueError('Historical candidate must be rejected by the dependency repair')
    trials = []
    for event in events:
        if event['kind']=='evaluation' and event['trial']['status']=='complete':
            trace = next(e['trace'] for e in events if e['kind']=='trace'
                and e['task_id']==event['trial']['task_id']
                and e['bundle_id']==event['trial']['bundle_id'])
            trials.append(dict(split=event['split'], trial=event['trial'], trace=trace))
    if len(trials) != len(records)-1:
        raise ValueError('Historical successful receipt coverage differs')
    evidence = dict(cleanup_verified=True, reason='conditional fresh plan dependency',
        evaluations_sha256=hashlib.sha256((out/'evaluations.jsonl').read_bytes()).hexdigest(),
        events_sha256=hashlib.sha256((out/'search/events.jsonl').read_bytes()).hexdigest(),
        valid_receipts_reused=len(trials), failed_attempts_retained=len(failed),
        checkpoint_retained=str(out/'search/engine/gepa_state.bin'),
        recovery_strategy='seeded callback replay, reject malformed historical proposal before GUI')
    recovery = dict(evaluations=trials, proposals=proposals, records=records,
        excluded_attempts=len(failed), search_dir='search-recovery-001',
        learning_dir='learning-recovery-001', result_file='training-result-recovery-001.json')
    # The old result, code, engine checkpoint and ledger are retained in place.
    migration = root/'maintenance/recovery-001.json'
    if migration.exists():
        raise FileExistsError('Recovery already claimed')
    write(migration, dict(**evidence, source_sha256=source_digest(), at=time.time()))
    study.recover_search(source_digest(), evidence)
    write(root/'RECOVERY-STARTED.json', dict(pid=os.getpid(), at=time.time(),
        starttime=Path('/proc/self/stat').read_text().rsplit(')',1)[1].split()[19],
        entry=str(Path(__file__).resolve()), study_id=study.identity,
        source_sha256=source_digest(), migration=str(migration)))
    fcntl.flock(lock, fcntl.LOCK_UN)
    return run(root/'campaign.json', out, recovery=recovery)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    args = parser.parse_args()
    with (args.root/'maintenance/inspection.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        raise SystemExit(recover(args.root, lock))
