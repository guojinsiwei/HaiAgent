"""Isolated, resumable OSWorld graph-learning experiment; no method-code edits.

Each attempt is immutable. Unknown requests and incomplete episodes are never
replayed. The three arms match candidate evaluation counts, not total cost.
"""
import argparse
import base64
from dataclasses import asdict
import hashlib
import itertools
import json
import os
from pathlib import Path
import random
import signal
import subprocess
import sys
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / 'SAGE/src'), str(ROOT)]


def read(p):
    return json.loads(Path(p).read_text(encoding='utf-8'))


def write(p, value):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.' + uuid4().hex + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    tmp.replace(p)


def graphs():
    from sage3 import Graph
    result = []
    for begin, advance, recover in itertools.product(
            [('converter', 'solver'), ('converter', 'planner', 'solver')],
            [('monitor', 'solver'), ('monitor', 'planner', 'solver'), ('planner', 'monitor', 'solver')],
            [('monitor', 'solver'), ('monitor', 'planner', 'solver'), ('planner', 'monitor', 'solver')]):
        try:
            result.append(Graph(begin=begin, advance=advance, recover=recover))
        except ValueError:
            pass
    return result


def validate(plan):
    from sage3 import Graph, Settings
    Settings(**plan['settings'])
    Graph.from_dict(plan['initial_graph'])
    sets = [set(plan['splits'][s]) for s in ('train', 'validation', 'test')]
    if any(not s for s in sets) or any(a & b for a, b in itertools.combinations(sets, 2)):
        raise ValueError('Splits must be nonempty and disjoint')
    rows = {r['uuid']: r for r in plan['tasks']}
    if len(rows) != len(plan['tasks']) or set.union(*sets) != set(rows):
        raise ValueError('Task manifest coverage differs')
    owners = {}
    for split, ids in plan['splits'].items():
        for tid in ids:
            group = rows[tid]['group']
            if group in owners and owners[group] != split:
                raise ValueError('Task asset group crosses splits')
            owners[group] = split
    if plan['rounds'] < 1 or len(set(plan['seeds'])) != len(plan['seeds']):
        raise ValueError('Invalid search schedule')
    return rows


def check_stop():
    if any((ROOT / n).exists() for n in ('USER-STOP', 'API-BLOCKED.json', 'HOLD.json')):
        raise RuntimeError('Campaign stopped; inspect retained evidence before resuming')


def append(value):
    with (ROOT / 'billing.jsonl').open('a', encoding='utf-8') as f:
        f.write(json.dumps(value, ensure_ascii=False) + '\n')
        f.flush()
        os.fsync(f.fileno())


def metered(client, role, category, **payload):
    """Conservative model-wide reservation, kept on unknown outcomes."""
    import fcntl
    check_stop()
    with (ROOT / 'billing.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = read(ROOT / 'budget-state.json') if (ROOT / 'budget-state.json').exists() else {'spent': 0, 'reserved': 0, 'calls': 0, 'last_end': 0}
        plan = read(ROOT / 'plan.json')
        bound = plan['request_reservation_tokens']
        if state['spent'] + state['reserved'] + bound > plan['max_total_tokens'] or state['calls'] >= plan['max_total_calls']:
            write(ROOT / 'HOLD.json', {'reason': 'campaign_budget', 'state': state})
            raise RuntimeError('Campaign budget reached')
        while time.time() < state['last_end'] + plan['request_interval_seconds']:
            check_stop()
            time.sleep(.2)
        request = uuid4().hex
        state['reserved'] += bound
        state['calls'] += 1
        write(ROOT / 'budget-state.json', state)
        append(dict(id=request, status='reserved', role=role, category=category, tokens=bound, at=time.time(), max_tokens=payload.get('max_tokens')))
        try:
            response = client.chat.completions.create(**payload)
        except Exception as exc:
            body = getattr(exc, 'body', {}) or {}
            body = body.get('error', body) if isinstance(body, dict) else {}
            quota = ' '.join(str(body.get(k, '')) for k in ('type', 'code', 'message')).lower()
            record = dict(id=request, status='unknown', role=role, category=category, error=type(exc).__name__, http_status=getattr(exc, 'status_code', None), at=time.time())
            append(record)
            # Stop new work on every ambiguous failed request. Never retry it.
            write(ROOT / ('API-BLOCKED.json' if 'quota' in quota or 'balance' in quota else 'HOLD.json'), record)
            raise
        usage = response.usage
        tokens = getattr(usage, 'total_tokens', None)
        if tokens is None:
            write(ROOT / 'HOLD.json', {'reason': 'unknown_usage', 'request': request})
            raise RuntimeError('Unknown provider usage; reservation retained')
        state['reserved'] -= bound
        state['spent'] += tokens
        state['last_end'] = time.time()
        write(ROOT / 'budget-state.json', state)
        append(dict(id=request, status='settled', role=role, category=category, tokens=tokens, usage=usage.model_dump(), at=time.time()))
        return response


def client_for(directory, split):
    from openai import OpenAI
    from sage3 import OpenCUAClient, Settings
    from types import SimpleNamespace
    plan = read(ROOT / 'plan.json')
    cfg = read(ROOT / 'runtime.json')
    sdk = OpenAI(base_url=cfg['base_url'], api_key=Path(cfg['api_key_file']).read_text().strip(), max_retries=0, timeout=plan['settings']['request_timeout'])

    class Actor(OpenCUAClient):
        def complete(self, role, state, images):
            self.active_role = role
            return super().complete(role, state, images)

    actor = Actor(base_url=cfg['base_url'], api_key='', client=sdk, settings=Settings(**plan['settings']))

    def create(**kwargs):
        role = actor.active_role
        kwargs['max_tokens'] = plan['role_output_caps'].get(role, 8192)
        return metered(sdk, role, split + ('.assistance' if role == 'repair' else '.project'), **kwargs)

    actor.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)), close=sdk.close)
    return actor


def one(jobfile):
    from sage3 import Graph, Settings, Trace
    from sage3.experiment import run_case
    from sage3.maintenance import RepairPolicy
    import wz7_env
    from gui_fixes import install_action_validation, protect_gui_commands
    plan = read(ROOT / 'plan.json')
    rows = validate(plan)
    job = read(jobfile)
    check_stop()
    install_action_validation()
    trace = Trace(ROOT / job['out'])
    def expired(*_):
        raise TimeoutError('Campaign episode deadline')
    signal.signal(signal.SIGALRM, expired)
    signal.signal(signal.SIGTERM, expired)
    signal.alarm(plan['settings']['seconds'] + 2100)
    try:
        grade = run_case(rows[job['task']]['task'], lambda t: protect_gui_commands(wz7_env.create_desktop(t, trace.directory)),
            lambda t: client_for(trace.directory, job['split']), trace=trace, settings=Settings(**plan['settings']), graph=Graph.from_dict(job['graph']),
            repair=RepairPolicy(**plan['repair']), split=job['split'], seed=0,
            case_version=json.dumps({'campaign': plan['identity'], 'role_caps': plan['role_output_caps']}))
        wz7_env.verify_cleanup(trace.directory)
        grade['wz7_cleanup_verified'] = True
        write(trace.directory / 'grade.json', grade)
    finally:
        signal.alarm(0)


def episode(tid, graph, split, out):
    from sage3.evolution import Trial
    check_stop()
    recovery = ROOT / 'zero-startup-recoveries.json'
    if recovery.exists():
        out = read(recovery).get(out, out)
    write(ROOT / (Path(out).parts[0] + '-progress.json'), dict(task=tid, split=split, graph_id=graph.identity, out=out, at=time.time()))
    directory = ROOT / out
    grade_path = directory / 'grade.json'
    adopted = ROOT / 'adopted-workers.json'
    if adopted.exists() and out in read(adopted):
        identity = read(adopted)[out]
        proc = Path('/proc') / str(identity['pid'])
        while proc.exists():
            stat = (proc / 'stat').read_text().split()
            if stat[21] != identity['proc_start'] or stat[2] == 'Z':
                break
            if (proc / 'cmdline').read_bytes().decode().split('\x00') != identity['argv']:
                raise RuntimeError('Adopted worker identity changed')
            time.sleep(2)
    if not directory.exists():
        job = ROOT / 'jobs' / (hashlib.sha256(out.encode()).hexdigest() + '.json')
        write(job, dict(task=tid, graph=graph.to_dict(), split=split, out=out))
        log = job.with_suffix('.log')
        with log.open('x') as stream:
            child = subprocess.Popen([sys.executable, '-Bu', str(Path(__file__).resolve()), '--one', str(job)], stdout=stream, stderr=subprocess.STDOUT)
            write(job.with_suffix('.worker.json'), {'pid': child.pid, 'job': str(job), 'at': time.time()})
            child.wait()
    if not grade_path.exists():
        raise RuntimeError('Incomplete prior attempt retained: ' + out)
    grade = read(grade_path)
    if grade.get('status') != 'graded' or grade.get('score') is None or not grade.get('wz7_cleanup_verified'):
        raise RuntimeError('Engineering failure retained without replay: ' + out)
    return Trial.from_run(directory, grade)


def proposal_model(seedroot):
    from openai import OpenAI
    from sage3 import Reply, Settings
    plan = read(ROOT / 'plan.json')
    cfg = read(ROOT / 'runtime.json')
    class Proposer:
        settings = Settings(**plan['settings'])
        def complete(self, role, state, images):
            check_stop()
            # Search archive contains only learning/validation outcomes.
            state = dict(state, archive=[read(p) for p in sorted(seedroot.glob('evolution/round-*/review.json'))])
            content = [{'type': 'text', 'text': json.dumps(state, ensure_ascii=False)}]
            for label, png in images:
                content.extend([{'type': 'text', 'text': label}, {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + base64.b64encode(png).decode()}}])
            with OpenAI(base_url=cfg['base_url'], api_key=Path(cfg['api_key_file']).read_text().strip(), max_retries=0, timeout=180) as sdk:
                r = metered(sdk, 'evolution', 'learning', model=self.settings.model, temperature=.7, reasoning_effort=self.settings.reasoning_effort,
                    max_tokens=8192, messages=[{'role': 'system', 'content': 'Optimize the five-role collaboration graph. Return the requested JSON. Use only development evidence; keep all five roles reachable.'}, {'role': 'user', 'content': content}])
            c = r.choices[0]
            return Reply(c.message.content or '', r.usage.prompt_tokens, r.usage.completion_tokens, c.finish_reason, request_id=r.id, model=r.model)
    return Proposer()


def run_seed(plan, seed):
    import fcntl
    from sage3 import Graph, Settings
    from sage3.evolution import assess, evolve
    with (ROOT / ('seed-%s.lock' % seed)).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        sr = ROOT / ('seed-%s' % seed)
        parent = Graph.from_dict(plan['initial_graph'])
        for arm in ('evolution', 'random'):
            current = parent
            for number in range(plan['rounds']):
                rng = random.Random('%s:%s:%s' % (seed, arm, number))
                rel = str(sr.relative_to(ROOT) / arm / ('round-%02d' % number))
                dest = ROOT / rel
                selected = dest / 'selected.json'
                if selected.exists():
                    current = Graph.from_dict(read(selected)['graph'])
                    continue
                if dest.exists():
                    raise RuntimeError('Incomplete search round retained: ' + rel)
                training_ids = rng.sample(plan['splits']['train'], plan['train_per_round'])
                validation = plan['splits']['validation'][:plan['validation_per_round']]
                if arm == 'evolution':
                    training = [episode(t, current, 'train', rel + '-train/' + t) for t in training_ids]
                    first_rel = rel + '-train/' + training_ids[0]
                    recovery = ROOT / 'zero-startup-recoveries.json'
                    first = ROOT / (read(recovery).get(first_rel, first_rel) if recovery.exists() else first_rel)
                    screen = (first / 'initial.png').read_bytes()
                    counter = iter(range(1000))
                    def evaluate(t, g):
                        return episode(t, g, 'validation', rel + '-validation/%03d/' % next(counter) + t)
                    try:
                        result = evolve(current, training, validation, proposal_model(sr), screen, evaluate, dest, settings=Settings(**plan['settings']))
                    except ValueError as exc:
                        # A malformed/no-change proposal is a failed search step.
                        if not dest.exists() or not (dest / 'proposal-reply.json').exists() or (dest / 'proposal.json').exists():
                            raise
                        result = {'approved': False, 'proposal_error': str(exc)}
                        write(dest / 'review.json', result)
                    if result['approved']:
                        current = Graph.load(dest / 'approved.json')
                else:
                    dest.mkdir(parents=True)
                    candidate = rng.choice([g for g in graphs() if g != current])
                    old = [episode(t, current, 'validation', rel + '/parent/' + t) for t in validation]
                    new = [episode(t, candidate, 'validation', rel + '/candidate/' + t) for t in validation]
                    result = assess(current, candidate, training_ids, old, new)
                    write(dest / 'review.json', result)
                    write(dest / 'proposal.json', {'graph': candidate.to_dict()})
                    if result['approved']:
                        current = candidate
                write(selected, {'graph': current.to_dict(), 'round': number})
            write(sr / (arm + '-final.json'), {'graph': current.to_dict()})
        # Test is first opened after both searches complete for this seed.
        for arm, graph in [('fixed', parent), ('evolution', Graph.load(sr / 'evolution-final.json')), ('random', Graph.load(sr / 'random-final.json'))]:
            for t in plan['splits']['test']:
                episode(t, graph, 'test', str(sr.relative_to(ROOT) / 'test' / arm / t))
        write(ROOT / ('seed-%s-status.json' % seed), {'state': 'completed', 'at': time.time()})


def run():
    import fcntl
    import wz7_env
    from sage3 import Graph, Settings
    from sage3.evolution import assess, evolve
    plan = read(ROOT / 'plan.json')
    validate(plan)
    wz7_env.verify_pins()
    with (ROOT / 'campaign.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check_stop()
        write(ROOT / 'status.json', {'state': 'running', 'pid': os.getpid(), 'at': time.time()})
        try:
            from concurrent.futures import ThreadPoolExecutor, as_completed
            failures = {}
            with ThreadPoolExecutor(max_workers=3) as pool:
                futures = {pool.submit(run_seed, plan, seed): seed for seed in plan['seeds']}
                for future in as_completed(futures):
                    seed = futures[future]
                    try:
                        future.result()
                    except Exception as exc:
                        failures[str(seed)] = str(exc)[:500]
                        write(ROOT / ('seed-%s-status.json' % seed), {'state': 'blocked', 'detail': str(exc)[:500], 'at': time.time()})
            if failures:
                raise RuntimeError('Seed failures retained: ' + json.dumps(failures))
            write(ROOT / 'status.json', {'state': 'completed', 'at': time.time()})
        except Exception as exc:
            write(ROOT / 'status.json', {'state': 'blocked', 'error_type': type(exc).__name__, 'detail': str(exc)[:500], 'at': time.time()})
            raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--one')
    parser.add_argument('--validate', action='store_true')
    args = parser.parse_args()
    if args.validate:
        rows = validate(read(ROOT / 'plan.json'))
        print(json.dumps({'valid': True, 'tasks': len(rows), 'legal_graphs': len(graphs())}))
    elif args.one:
        one(args.one)
    else:
        run()
