"""Frozen B cohort and native evaluators. Initialize once before dispatch threads.

The caller owns model access and must supply solve(spec) -> True. No credentials,
solver, loader or transport from the historical campaign are installed here.
"""
from collections import Counter
from copy import deepcopy
from functools import lru_cache
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import sys


BASE = Path('/mnt/data3/surf3')
V = (BASE / 'dv4-original-25-20261219/live').resolve()
RETRY = (BASE / 'dv4-original-retry6-20261219/live').resolve()
Q = BASE / 'dv5-pair25-20261219'
F = BASE / 'delta-five-20261217'
LOCK = 'c7c82b9b0a46d1528f5cba7712597542b8bafd070222a8dd956bf3273be81447'
RETRY_LOCK = '697c5558353a45c82f9602faa4bc7e1048d052d045c33b80ed30094224232d58'
V4 = 'd5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea'


def _require(ok, what):
    if not ok:
        raise ValueError('B25: ' + str(what))


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _read(path):
    return json.loads(Path(path).read_bytes())


def _receipt(path, data):
    with path.open('x', encoding='utf-8') as f:
        json.dump(data, f, indent=2)


def _cohort():
    _require(_sha(V/'checked.json') == LOCK and _sha(RETRY/'checked.json') == RETRY_LOCK, 'changed plan')
    plan, retry = [_read(root/'checked.json') for root in (V, RETRY)]
    for name, expected in plan['files'].items():
        _require(_sha(name) == expected, name)
    smoke = _read(V/'smoke.json')
    _require(smoke['mode'] == 'smoke' and smoke['source'] == V4 and len(smoke['offline']) == 5
             and smoke['signature'] == hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(',', ':')).encode()).hexdigest(),
             'historical smoke mismatch')
    repaired = {retry['replaces'][a['job']]: a for a in retry['jobs']}
    _require(len(repaired) == 6 and set(repaired) <= {a['job'] for a in plan['jobs']}, 'unmatched repairs')
    rows, environments = [], {}
    for old in plan['jobs']:
        row = old['row']
        job = repaired.get(old['job'], old)
        _require(job['row'] == row and old['behavior'] == job['behavior'] == V4, row['id'])
        root = RETRY if old['job'] in repaired else V
        d = root/'runs'/job['job']
        result = _read(d/'outcome.json')
        grade = _read(d/'parent/audit/official.json')
        _require(result['status'] == 'scored' and result['task'] == grade['id'] == row['id']
                 and result['experiment'] == job['experiment'] and result['label'] == 'delta_v4'
                 and result['score'] == grade['score'] and grade['score'] in (0, 1), row['id'])
        rows.append(row)
        environments[row['id']] = result['environment']
    _require(len(environments) == 25 and Counter(r['benchmark'] for r in rows) ==
             {k: 5 for k in ('sweverified','tb21','appworld','swepro','longcli')}, 'cohort')
    return rows, environments


def _verified_adapter():
    # Same five per-instance material and checkout pins as the B cohort coredata.py.
    from swe import adapter_swe as swe
    _require(Path(swe.__file__) == F/'swe/adapter_swe.py', 'Verified adapter')
    materials = _read(Q/'sv-materials.json')
    checkouts = _read(Q/'sv-checkouts.json')
    swe.VERIFIED = tuple(materials)

    def verified(task):
        meta = materials[task]
        mod = swe.verified_module()
        original = mod.READ
        mod.READ = lambda p: {task: meta['files']} if p == mod.ROOT/'hashes.json' else original(p)
        _require(meta['task'] == task and meta['batch'] in (25, 35) and mod.materialize(meta) == meta, task)
        return mod, meta

    def pinned(path):
        if path.parent.parent == swe.SV/'prep' and path.name == 'ok.json' and path.parent.name in materials:
            pin = checkouts[path.parent.name]
            _require(not path.exists() or _read(path) == pin, 'checkout changed')
            return pin
        return _read(path)

    swe._verified = verified
    swe.read = pinned
    return swe


@lru_cache(maxsize=1)
def prepare_bench():
    sys.dont_write_bytecode = True
    rows, expected = _cohort()
    by_id = {r['id']: r for r in rows}
    cwd, paths = Path.cwd(), sys.path[:]
    try:
        # launch resolves assets against cwd at import time. Restore it before any worker starts.
        os.chdir(V)
        sys.path[:0] = [str(V), str(F), str(Q)]
        from delta2_evo.datasets import host
        from delta2_evo.deployment import launch
        import app_plan
        _require(Path(host.__file__) == V/'delta2_evo/datasets/host.py' and launch.ROOT == V
                 and Path(launch.__file__) == V/'delta2_evo/deployment/launch.py', 'historical runtime')
        adapters = {k: importlib.import_module(m+'.adapter') for k, m in
                    [('tb21','tbnew'), ('longcli','longnew'), ('swepro','pronew')]}
        adapters['sweverified'] = _verified_adapter()
        for k, m in adapters.items():
            group = [r for r in rows if r['benchmark'] == k]
            actual = [m.one(k,t) for t in m.VERIFIED] if k == 'sweverified' else m.catalog(k)
            _require(actual == group, k+' catalog drift')
        for image in {r['image_id'] for r in rows}:
            _require(host.image_id(image) == image, image)
        data = launch.META['app_data'].resolve()
        image = launch.META['app_image']
        members = app_plan.members(data,'test_normal') - app_plan.members(data,'train')
        _require(host.image_id(image) == app_plan.IMAGE, 'AppWorld image')
    finally:
        os.chdir(cwd)
        sys.path[:] = paths

    def evaluate(job, audit, scratch, solve):
        row = by_id[job['task']]
        b, task = row['benchmark'], row['task']
        _require(all(row[k] == job[k] for k in ('benchmark','group','split'))
                 and row['id'] == b+':'+task, 'job identity')
        audit, scratch = Path(audit).resolve(), Path(scratch).resolve()
        _require(not any(p.is_relative_to(root) for p in (audit, scratch) for root in (V, RETRY, F, Q)),
                 'historical output path')
        audit.mkdir(parents=True, exist_ok=True)
        _require(not (audit/'official.json').exists() and not scratch.exists(), 'expected fresh attempt')

        def invoke(spec):
            args = spec['dockerArgs']
            _require(spec['image'] == row['image_id'] and spec['workspace'] == row['workdir']
                     and args.count('--network') == 1, 'solve spec')
            network = args[args.index('--network')+1]
            if b == 'appworld':
                _require(re.fullmatch(r'delta2-[0-9a-f]{20}', network)
                         and host.docker('network','inspect','--format','{{.Internal}}',network).strip() == b'true',
                         'expected internal AppWorld network')
            else:
                _require(network == 'none', 'expected offline solve')
            return solve(spec)

        if b == 'appworld':
            _require(task in members and row['image_id'] == app_plan.IMAGE
                     and row['spec'] == _sha(data/'tasks'/task/'specs.json'), 'AppWorld identity')
            scratch.mkdir(parents=True)
            environment, score = host.appworld(task, job, scratch, invoke, data, image)
        else:
            result = adapters[b].evaluate(row, job, audit, scratch, invoke)
            _require(result.get('id', row['id']) == row['id'], 'grade identity')
            _receipt(audit/'benchmark-receipt.json', result)
            environment, score = host.digest(row), result['score']
        _require(type(score) in (int, float, bool) and score in (0, 1), 'invalid score')
        _require(environment == expected[row['id']], 'environment drift for '+row['id'])
        grade = dict(id=row['id'], score=int(score))
        if (audit/'official.json').exists():
            old = _read(audit/'official.json')
            _require(all(old[k] == v for k,v in grade.items()), 'conflicting grade')
        else:
            _receipt(audit/'official.json', grade)
        return environment

    return deepcopy(rows), evaluate, host, launch
