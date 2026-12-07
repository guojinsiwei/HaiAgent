"""Evaluate frozen graphs on a disjoint 30-task extension; no learning."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
import os
from pathlib import Path
import time

import parallel_test_queue as parallel
from random_recovery_queue import scoped_write, check_stop

c = parallel.c
ROOT = Path(__file__).resolve().parent


def run(validate=False):
    parallel.wz7_env.verify_pins()
    plan = c.read(ROOT / 'plan.json')
    c.validate(plan)
    assert plan['seeds'] == [2302] and len(plan['splits']['test']) == 30
    graphs = c.read(ROOT / 'frozen-graphs.json')
    queue = [(task, parallel.Graph.from_dict(graphs[arm]), 'seed-2302/test/' + arm + '/' + task)
             for task in plan['splits']['test'] for arm in ('fixed', 'evolution', 'random')]
    assert len(queue) == 90 and len({x[2] for x in queue}) == 90
    if validate:
        print('Validated 30 new tasks x 3 frozen graphs, 90 independent outputs')
        return
    with (ROOT / 'campaign.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        c.check_stop()
        c.write(ROOT / 'status.json', dict(state='running', pid=os.getpid(), at=time.time(),
            entry=__file__, task_concurrency=15, api_concurrency=15, expected=90, learning=False))
        results = {}
        with ThreadPoolExecutor(max_workers=15) as pool:
            futures = {pool.submit(c.episode, task, graph, 'test', out): out for task, graph, out in queue}
            for future in as_completed(futures):
                out = futures[future]
                try:
                    future.result()
                    results[out] = 'graded'
                except Exception as exc:
                    results[out] = str(exc)[:500]
                c.write(ROOT / 'progress.json', dict(at=time.time(), expected=90, finished=len(results),
                    valid=sum(v == 'graded' for v in results.values()), results=results))
        c.write(ROOT / 'status.json', dict(state='finished', at=time.time(), valid=sum(v == 'graded' for v in results.values()),
                                         unscored=sum(v != 'graded' for v in results.values())))


if __name__ == '__main__':
    c.__file__ = __file__
    c.metered = parallel.metered
    c.write = scoped_write
    c.check_stop = check_stop
    parser = argparse.ArgumentParser()
    parser.add_argument('--one')
    parser.add_argument('--validate', action='store_true')
    args = parser.parse_args()
    if args.one:
        c.one(args.one)
    else:
        run(args.validate)
