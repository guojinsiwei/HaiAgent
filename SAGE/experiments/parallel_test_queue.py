"""Frozen tests with 15 task slots and transaction-safe shared billing."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import time
from uuid import uuid4

import parallel_campaign as c
from resume_test_queue import check_pending
import wz7_env
from sage3 import Graph

ROOT = Path(__file__).resolve().parent
ADMISSION_INTERVAL = 1


@contextmanager
def billing_lock():
    with (ROOT / 'billing.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


@contextmanager
def request_slot():
    handle = None
    while handle is None:
        c.check_stop()
        for index in range(15):
            candidate = (ROOT / ('api-slot-%02d.lock' % index)).open('a')
            try:
                fcntl.flock(candidate, fcntl.LOCK_EX | fcntl.LOCK_NB)
                handle = candidate
                break
            except BlockingIOError:
                candidate.close()
        if handle is None:
            time.sleep(.2)
    try:
        yield
    finally:
        handle.close()


def metered(client, role, category, **payload):
    plan = c.read(ROOT / 'plan.json')
    bound = plan['request_reservation_tokens']
    with request_slot():
        while True:
            c.check_stop()
            with billing_lock():
                c.check_stop()
                state = c.read(ROOT / 'budget-state.json')
                if state['spent'] + state['reserved'] + bound > plan['max_total_tokens'] or state['calls'] >= plan['max_total_calls']:
                    c.write(ROOT / 'HOLD.json', {'reason': 'campaign_budget', 'state': state})
                    raise RuntimeError('Campaign budget reached')
                if time.time() >= state.get('next_start', 0):
                    identity = uuid4().hex
                    state['reserved'] += bound
                    state['calls'] += 1
                    state['next_start'] = time.time() + ADMISSION_INTERVAL
                    c.write(ROOT / 'budget-state.json', state)
                    c.append(dict(id=identity, status='reserved', role=role, category=category,
                                  tokens=bound, at=time.time(), max_tokens=payload.get('max_tokens')))
                    break
            time.sleep(.2)
        try:
            response = client.chat.completions.create(**payload)
            tokens = getattr(response.usage, 'total_tokens', None)
            if type(tokens) is not int or tokens < 0:
                raise RuntimeError('Unknown usage')
        except Exception as exc:
            with billing_lock():
                record = dict(id=identity, status='unknown', role=role, category=category,
                              error=type(exc).__name__, at=time.time())
                c.append(record)
                c.write(ROOT / 'HOLD.json', record)
            raise
        with billing_lock():
            state = c.read(ROOT / 'budget-state.json')
            state['reserved'] -= bound
            state['spent'] += tokens
            state['last_end'] = time.time()
            c.write(ROOT / 'budget-state.json', state)
            c.append(dict(id=identity, status='settled', role=role, category=category,
                          tokens=tokens, usage=response.usage.model_dump(), at=time.time()))
        return response


def jobs():
    plan = c.read(ROOT / 'plan.json')
    c.validate(plan)
    assert plan['seeds'] == [2302]
    pending = c.read(ROOT / 'pending-unknown-test-cases.json')
    root = ROOT / 'seed-2302'
    graphs = [('fixed', Graph.from_dict(plan['initial_graph'])),
              ('evolution', Graph.load(root / 'evolution-final.json')),
              ('random', Graph.load(root / 'random-final.json'))]
    result = []
    for arm, graph in graphs:
        for task in plan['splits']['test']:
            out = f'seed-2302/test/{arm}/{task}'
            if check_pending(out, task, pending):
                continue
            grade = ROOT / out / 'grade.json'
            if grade.exists():
                g = c.read(grade)
                if g.get('status') == 'graded' and g.get('score') is not None and g.get('wz7_cleanup_verified'):
                    continue
            result.append((task, graph, out))
    return result


def run():
    wz7_env.verify_pins()
    with (ROOT / 'campaign.lock').open('a') as lock, (ROOT / 'seed-2302.lock').open('a') as seed_lock:
        for handle in [lock, seed_lock]:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        c.check_stop()
        queue = jobs()
        c.write(ROOT / 'status.json', dict(state='running', pid=os.getpid(), entry=__file__,
                                         at=time.time(), task_concurrency=15, api_concurrency=15))
        failures = {}
        completed = 0
        with ThreadPoolExecutor(max_workers=15) as pool:
            futures = {pool.submit(c.episode, task, graph, 'test', out): out for task, graph, out in queue}
            for future in as_completed(futures):
                out = futures[future]
                try:
                    future.result()
                    completed += 1
                except Exception as exc:
                    failures[out] = str(exc)[:500]
                c.write(ROOT / 'parallel-test-progress.json', dict(at=time.time(), total=len(queue),
                    completed=completed, failures=failures, unfinished=sum(not f.done() for f in futures)))
        c.write(ROOT / 'status.json', dict(state='blocked' if failures else 'completed_with_pending',
                                         at=time.time(), failures=failures, pending_unknown=c.read(ROOT / 'pending-unknown-test-cases.json')))


if __name__ == '__main__':
    c.metered = metered
    c.__file__ = __file__  # Future workers enter this wrapper; host method code stays frozen.
    parser = argparse.ArgumentParser()
    parser.add_argument('--one')
    parser.add_argument('--validate', action='store_true')
    args = parser.parse_args()
    if args.one:
        c.one(args.one)
    elif args.validate:
        wz7_env.verify_pins()
        print('Remaining frozen test jobs:', len(jobs()))
    else:
        run()
