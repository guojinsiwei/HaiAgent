"""R8 task selection. No validation trajectory, outcome or score enters ranking.

The training cohort is enriched for *historical* task-local memory opportunities.
New runs must still establish memory availability at the intervention itself.
"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess


SEED = 'delta-r8-memory-cohort-1'
DOMAINS = ('appworld', 'swegym')
R7 = frozenset(('swegym:modin-project__modin-7200', 'swegym:facebookresearch__hydra-921',
                'swegym:conan-io__conan-10408', 'swegym:pandas-dev__pandas-50627'))
PRIOR = ('delta-r61-20261216', 'delta-r611-20261216', 'delta-r611-wave2-20261216')
REFUSED = frozenset(('swegym:python__mypy-15159',))


def need(flag, message):
    if not flag:
        raise ValueError(message)


def rank(value):
    return sha256((SEED + '/' + value).encode()).hexdigest()


def balanced(items):
    """Prefer lower-priority tier number, then the least used eligible group."""
    ordered, used = [], Counter()
    todo = list(items)
    while todo:
        row = min(todo, key=lambda x: (x[0], used[x[1]], x[2], rank(x[3])))
        used[row[1]] += 1
        ordered.append(row[3])
        todo.remove(row)
    return ordered


def select(rows, memory, ready, validation_paths, diagnostics, prior=R7):
    history = {r['task']: r for r in rows}
    manifest = {r['id']: r for r in ready}
    need(len(history) == len(rows) and set(history) == set(memory), 'history coverage')
    need(len(ready) == len(manifest), 'duplicate ready id')
    need(all(r['split'] in ('validation','train') and r['benchmark'] in DOMAINS
             for r in ready), 'invalid manifest')
    training = {r['group'] for r in ready if r['split']=='train'}
    validation = {r['group'] for r in ready if r['split']=='validation'}
    need(not training & validation, 'repository/scenario overlap')
    native, ordered, holds = {}, [], []
    for key, r in history.items():
        need(r['split']=='train' and r['status']=='matched' and key in manifest and
             manifest[key]['split']=='train' and manifest[key]['group']==r['group'] and
             manifest[key]['benchmark']==r['domain'], 'history split mismatch')
        arms = [a for a in ('parent','child') if r[a]['policy'][r['state']]=='native']
        need(len(arms) <= 1, 'ambiguous control')
        if arms:
            native[key] = arms[0]
    for key in validation_paths:
        need(key in manifest and manifest[key]['split']=='validation' and key not in history,
             'unexpected held-out task')
    audit = {'seed':SEED,'domains':{},'excluded_r7':sorted(set(history) & prior),
             'excluded_refusal':sorted(set(history) & REFUSED),
             'training_previously_used_r61':sorted(set(history) & diagnostics),
             'validation_ever_used_r52':sorted(validation_paths),
             'validation_diagnosed_r61':sorted(set(validation_paths) & diagnostics)}
    for d in DOMAINS:
        options, candidates = [], []
        for task, r in history.items():
            if r['domain']!=d or task in prior or task in REFUSED or task not in native:
                continue
            m = memory[task][native[task]]
            # A stale memory can guide a recheck, never direct application.
            if m['applicable'] + m['recheck'] == 0:
                continue
            options.append((int(task in diagnostics),r['group'],int(m['rival']==0),task))
        for task in validation_paths:
            row = manifest[task]
            if row['benchmark']==d:
                candidates.append((int(task in diagnostics),row['group'],0,task))
        train_ids, val_ids = balanced(options), balanced(candidates)
        ordered.extend(train_ids)
        holds.extend(val_ids)
        audit['domains'][d] = dict(
            native_memory=len(train_ids), train_groups=len({history[k]['group'] for k in train_ids}),
            available_validation=len(val_ids), validation_groups=len({manifest[k]['group'] for k in val_ids}),
            validation_before_r61_diagnostics=len(set(val_ids)-diagnostics))
    audit['native_arms'] = {task:native[task] for task in ordered}
    audit['historical_opportunities'] = {task:memory[task][native[task]] for task in ordered}
    audit['validation_without_tape_or_control'] = sorted(r['id'] for r in ready
        if r['split']=='validation' and r['id'] not in validation_paths)
    return {'train':[history[k] for k in ordered],
            'validation':[manifest[k] for k in holds],
            'validation_paths':{k:str(validation_paths[k]) for k in holds},
            'audit':audit}


def validation_sources(home, ready):
    """Read only assignment/transport metadata. Never load answer or grade values."""
    path = home/'delta-r52-train-20261215-r3p-fix'
    expected = {r['id']:r for r in ready if r['split']=='validation'}
    paths, exposed = {}, set()
    for f in sorted(path.glob('runs/*/batch.json')):
        batch=json.loads(f.read_bytes())
        if batch['phase']!='validation':
            continue
        row, = batch['rows']
        task = row['id']
        need(expected.get(task)==row and task not in exposed, 'unknown validation assignment')
        exposed.add(task)
        directory = f.parent/sha256(json.dumps(task,separators=(',',':')).encode()).hexdigest()[:16]
        folder = directory/'parent'/'audit'
        if not all((folder/k).is_file() for k in ('tape.json','official.json','pair-transport.json')):
            continue
        job=json.loads((directory/'parent'/'job.json').read_bytes())
        rec=json.loads((folder/'pair-transport.json').read_bytes())
        need(job['task']==task and job['split']=='validation' and job['arm']=='parent'
             and job['policy']=={'solo':'native','rival':'native'},'incorrect held-out origin')
        if rec.get('ok') and not rec.get('unsettled'):
            paths[task]=directory
    need(set(expected)==exposed,'changed held-out cohort')
    diagnostics = set()
    for name in PRIOR:
        need((home/name/'campaign.json').is_file(),'missing R6.1 assignment history')
        for f in (home/name).glob('runs/*/child/job.json'):
            job=json.loads(f.read_bytes())
            diagnostics.add(job['task'])
    return paths,diagnostics,exposed


def build(root=None):
    import train
    root = Path(root or Path.cwd()).resolve()
    need(root==Path.cwd().resolve() and root==train.ROOT.resolve(),'use staged R8 root')
    ready = train.available(train.pool())
    rows = json.loads((root/'history-r6.json').read_bytes())['rows']
    need(len(rows)==134,'training count')
    memory = json.loads(subprocess.check_output(
        [str(root/'assets/node/bin/node'),str(root/'pool8.mjs'),str(root)], timeout=180))
    paths, diagnostics, exposed = validation_sources(root.parent,ready)
    result=select(rows,memory,ready,paths,diagnostics)
    result['audit'].update(validation_ever_used_r52=sorted(exposed),
        training_history_sha256=sha256((root/'history-r6.json').read_bytes()).hexdigest())
    return result


if __name__=='__main__':
    p=build()
    print(json.dumps({'train':[r['task'] for r in p['train']],
                      'validation':[r['id'] for r in p['validation']],
                      'domains':p['audit']['domains']},indent=2))
