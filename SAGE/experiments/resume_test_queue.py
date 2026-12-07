"""Resume frozen test arms, isolating explicitly audited unknown-charge cases."""
import argparse
import fcntl
import hashlib
import os
from pathlib import Path
import time

import parallel_campaign as campaign
import wz7_env
from sage3 import Graph

ROOT = Path(__file__).resolve().parent


def check_pending(out, task, pending):
    row = pending.get(out)
    if row is None:
        return False
    grade_path = ROOT / out / 'grade.json'
    if hashlib.sha256(grade_path.read_bytes()).hexdigest() != row['grade_sha256']:
        raise RuntimeError('Pending evidence changed: ' + out)
    grade = campaign.read(grade_path)
    if grade['task_id'] != task or grade.get('score') is not None or not grade.get('wz7_cleanup_verified'):
        raise RuntimeError('Invalid pending case: ' + out)
    return True


def main(validate_only=False):
    plan = campaign.read(ROOT / 'plan.json')
    campaign.validate(plan)
    wz7_env.verify_pins()
    assert plan['seeds'] == [2302]
    pending = campaign.read(ROOT / 'pending-unknown-test-cases.json')
    root = ROOT / 'seed-2302'
    graphs = [('fixed', Graph.from_dict(plan['initial_graph'])),
              ('evolution', Graph.load(root / 'evolution-final.json')),
              ('random', Graph.load(root / 'random-final.json'))]
    for arm, graph in graphs:
        for task in plan['splits']['test']:
            out = f'seed-2302/test/{arm}/{task}'
            if out in pending:
                check_pending(out, task, pending)
    if validate_only:
        print('Frozen test queue and pending evidence validated')
        return
    with (ROOT / 'campaign.lock').open('a') as lock, (ROOT / 'seed-2302.lock').open('a') as seed_lock:
        for handle in (lock, seed_lock):
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        campaign.check_stop()
        campaign.write(ROOT / 'status.json', dict(state='running', pid=os.getpid(), at=time.time(),
                                                 entry=__file__, pending_unknown=len(pending)))
        try:
            for arm, graph in graphs:
                for task in plan['splits']['test']:
                    campaign.check_stop()
                    out = f'seed-2302/test/{arm}/{task}'
                    if check_pending(out, task, pending):
                        continue
                    campaign.episode(task, graph, 'test', out)
            state = 'completed_with_pending' if pending else 'completed'
            campaign.write(ROOT / 'status.json', dict(state=state, at=time.time(), pending_unknown=list(pending)))
            campaign.write(ROOT / 'seed-2302-status.json', dict(state=state, pending_unknown=list(pending)))
        except Exception as exc:
            campaign.write(ROOT / 'status.json', dict(state='blocked', at=time.time(), detail=str(exc)[:500]))
            raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--validate', action='store_true')
    main(parser.parse_args().validate)
