"""Score verified training pairs and pass only bounded, anonymous observations onward."""
from collections import Counter
import re


ARMS = ('incumbent', 'candidate')
COUNTS = ('tools failures repeats misses stalls read_stalls edits checks passes '
          'monitor_stalls switches semantic_plan_failed evo_started evo_switched '
          'evo_kept evo_skipped evo_followed evo_progress review_veto memory_recall').split()
FLAGS = dict(repeat='r', miss='m', failure='f', stalled='s', after_edit='e',
             rival='v', memory='a', read_stall='d', monitor_stall='j')
DECISIONS = {'continue':'C', 'switch':'S', 'evo_switch':'X', 'evo_keep':'K', 'evo_skip':'V'}
TOOLS = dict(read='r', search='s', edit='e', check='t', shell='b', other='o')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _pairs(rows):
    tasks, jobs = set(), set()
    accepted = []
    for row in rows:
        require(row.get('split') == 'train', 'non-training feedback')
        domain, task = row.get('domain'), row.get('task')
        require(domain in ('swegym', 'appworld'), 'unexpected domain')
        require(isinstance(task, str) and task and task not in tasks, 'missing or duplicate task')
        tasks.add(task)
        cases = row['cases']
        require(set(cases) == set(ARMS), 'expected exactly two arms')
        for label in ARMS:
            case = cases[label]
            require(case.get('split', 'train') == 'train' and case.get('task') == task
                    and case.get('label', label) == label, 'case identity mismatch')
            job = case.get('job')
            require(isinstance(job, str) and job and job not in jobs, 'missing or duplicate job')
            jobs.add(job)
            require(case.get('status') in ('scored', 'error'), 'incomplete case')
            if case['status'] == 'scored':
                score = case.get('score')
                require(type(score) is int and score in (0, 1), 'invalid official score')
                require(case.get('environment'), 'missing environment')
        left, right = (cases[k] for k in ARMS)
        if 'error' in (left['status'], right['status']):
            continue
        require(left['environment'] == right['environment'], 'environment mismatch')
        accepted.append((domain, left, right))
    return accepted


def _action(value):
    m = re.fullmatch(r'(read|search|edit|check|shell|other)([+!?=*]{0,5})', value)
    require(m, 'unknown action')
    return TOOLS[m[1]] + m[2]


def _window(example):
    before, after = example['before'], example['after']
    require(len(before) <= 4 and len(after) <= 6, 'oversized decision window')
    decision = example['decision']
    require(decision in DECISIONS, 'unknown decision')
    flags = ''.join(symbol for key, symbol in FLAGS.items() if key in example['context'])
    return (flags + DECISIONS[decision] + ''.join(map(_action, before)) +
            '>' + ''.join(map(_action, after)))


def _trace(features):
    require(features.get('split', 'train') == 'train' and features.get('prefix_state', 'none') == 'none'
            and not features.get('prefix_tools'), 'expected whole-task training features')
    counts = [features.get(k, 0) for k in COUNTS]
    # Separate actual tool use after switching from tool use after keeping a route.
    counts.append(features.get('contexts', {}).get('evo_switch', {}).get('followed', 0))
    require(all(type(v) is int and 0 <= v < 1_000_000 for v in counts), 'invalid event count')
    return dict(counts=counts, windows=[_window(w) for w in features.get('examples', [])[:4]])


def summarize(rows, feature_fn):
    """Caller verifies official receipts. Validate the entire manifest before opening journals."""
    rows = list(rows)
    pairs = _pairs(rows)
    by_domain = Counter()
    won = lost = incumbent = candidate = 0
    evidence = []
    for domain, left, right in pairs:
        a, b = left['score'], right['score']
        by_domain[domain] += 1
        won += b > a
        lost += b < a
        incumbent += a
        candidate += b
        evidence.append(dict(domain=domain, incumbent=dict(score=a, **_trace(feature_fn(left))),
                             candidate=dict(score=b, **_trace(feature_fn(right)))))
    return dict(split='train', assigned=len(rows), matched=len(pairs), missing=len(rows)-len(pairs),
                won=won, lost=lost, tied=len(pairs)-won-lost, incumbent_passed=incumbent,
                candidate_passed=candidate, by_domain=dict(by_domain), evidence=evidence,
                columns=COUNTS + ['evo_switch_followed'],
                legend=dict(flags=FLAGS.copy(), decisions=DECISIONS.copy(), actions=TOOLS.copy(),
                            format='flags DECISION actions-through-trigger > following-actions. '
                                   '+ local pass, ! failure, ? miss, = repeat, * state change. '
                                   'Examples are selected windows. evo_followed counts commits with '
                                   'observed tool use. evo_progress counts local positive checks. '
                                   'Only official score defines a win. Wins favor the candidate.'))
