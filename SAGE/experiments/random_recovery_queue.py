"""One authorized fresh attempt per unfinished random-arm task."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
import os
from pathlib import Path
import time

import parallel_test_queue as parallel

c = parallel.c
ROOT = Path(__file__).resolve().parent
BASE_WRITE = c.write
BASE_STOP = c.check_stop
REQUEST_FAILED = False


def scoped_write(path, value):
    global REQUEST_FAILED
    if Path(path) == ROOT / 'HOLD.json' and value.get('status') == 'unknown':
        # Only the affected worker stops. The shared unknown reservation remains.
        REQUEST_FAILED = True
        path = ROOT / 'request-holds' / (value['id'] + '.json')
    BASE_WRITE(path, value)


def check_stop():
    BASE_STOP()
    if REQUEST_FAILED:
        raise RuntimeError('This worker has an unknown request; no replay')


def run():
    parallel.wz7_env.verify_pins()
    manifest = c.read(ROOT / 'random-recovery-17/manifest.json')
    with (ROOT / 'campaign.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check_stop()
        c.write(ROOT / 'status.json', dict(state='running', pid=os.getpid(), entry=__file__,
                                         at=time.time(), task_concurrency=17, arm='random-recovery'))
        results = {}
        graph = parallel.Graph.load(ROOT / 'seed-2302/random-final.json')
        with ThreadPoolExecutor(max_workers=17) as pool:
            futures = {pool.submit(c.episode, row['task'], graph, 'test', row['out']): row
                       for row in manifest['jobs']}
            for future in as_completed(futures):
                row = futures[future]
                try:
                    future.result()
                    results[row['task']] = {'state': 'graded', 'out': row['out']}
                except Exception as exc:
                    results[row['task']] = {'state': 'failed', 'out': row['out'], 'error': str(exc)[:500]}
                c.write(ROOT / 'random-recovery-17/progress.json', dict(at=time.time(), results=results,
                    unfinished=sum(not f.done() for f in futures)))
        c.write(ROOT / 'status.json', dict(state='recovery_finished', at=time.time(), results=results,
                                         other_arms_pending=True))


if __name__ == '__main__':
    c.__file__ = __file__
    c.metered = parallel.metered
    c.write = scoped_write
    c.check_stop = check_stop
    parser = argparse.ArgumentParser()
    parser.add_argument('--one')
    args = parser.parse_args()
    if args.one:
        c.one(args.one)
    else:
        run()
