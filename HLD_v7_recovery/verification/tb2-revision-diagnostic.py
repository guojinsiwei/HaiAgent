"""Assemble isolated TB2 diagnostic campaigns from the frozen V7 configuration."""
import argparse
import io
import copy
import tarfile
import base64
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
import importlib.util
import json
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import zlib

if 'eight' not in globals():
    path = Path(__file__).with_name('tb2-critic8.py')
    spec = importlib.util.spec_from_file_location('eight', path)
    eight = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(eight)

pilot = eight.pilot
check, read, save, once = pilot.check, pilot.read, pilot.save, pilot.rewrite_once
PRIOR = eight.TARGET
TARGET = PRIOR.with_name('tb2-hld-v7-revision-diagnostic4-20261202')
FIRST_BATCH = TARGET
TASKS = ['distribution-search', 'db-wal-recovery', 'raman-fitting']
TRIALS = [('hld-new', task) for task in TASKS] + [('hld-old', 'raman-fitting')]
METHODS = {'hld-new': 'HLD V7 revision', 'hld-old': 'HLD V7 frozen'}
FROZEN_EIGHT = '--frozen-eight' in sys.argv
IMAGE_RETEST = '--image-grounding-retest' in sys.argv
NEXT_QUOTA_RETRY = '--paired-next-quota-retry5' in sys.argv
NEXT_EIGHT = '--paired-next-eight' in sys.argv or NEXT_QUOTA_RETRY
ROUND_EIGHT = '--paired-round-eight' in sys.argv
TRACE_FLAG = '--paired-round-eight' if ROUND_EIGHT else '--paired-next-quota-retry5' if NEXT_QUOTA_RETRY else '--paired-next-eight' if NEXT_EIGHT else '--trace25-eight'
TRACE25 = TRACE_FLAG in sys.argv
RECORDED = '--paired-repair-recorded' in sys.argv or TRACE25
TRACE_TASKS = ['path-tracing', 'write-compressor', 'raman-fitting', 'bn-fit-modify', 'headless-terminal',
               'pytorch-model-recovery', 'log-summary-date-ranges', 'sparql-university']
if NEXT_QUOTA_RETRY:
    TRACE_TASKS = ['path-tracing', 'write-compressor', 'headless-terminal', 'pytorch-model-recovery', 'sparql-university']
HELDOUT_QUOTA_RETRY = '--iteration-paired-ten-quota-retry' in sys.argv
HELDOUT_TEN = '--iteration-paired-ten' in sys.argv or HELDOUT_QUOTA_RETRY
ITERATION_EIGHT = '--iteration-paired-eight' in sys.argv or IMAGE_RETEST or HELDOUT_TEN or RECORDED
PAIRED_EIGHT = '--selective-paired-eight' in sys.argv or ITERATION_EIGHT
SELECTIVE_EIGHT = '--selective-eight' in sys.argv or PAIRED_EIGHT
RECOVERY_EIGHT = '--recovery-eight' in sys.argv or FROZEN_EIGHT or SELECTIVE_EIGHT
REPAIRED = '--repaired-eight' in sys.argv or RECOVERY_EIGHT
FROZEN_TREE = '7dbb64bfec26c4c5ad358a44ad39967841c331a613507589cf9f24a9efc60053'
REPAIRED_TREE = '5a5e39bf5cfe3871d294c7d5f093fc859434dccdc659583634fdf40578f3e3b6'
RECOVERY_TREE = '53b6014ae0e45852a02f36235bcd2bb82395500ad902162d29d6e742d35b53fc'
SELECTIVE_TREE = 'd6bb49b50714b5e9c5f8772406f08f9e426f4cae2d7c22ed66f14ce366b7ce56'
ITERATION_TREE = '4322b7a736c32ec669c6988bc85b8b6a510f38f05068ec07289fe9980f5b288e'
ITERATION_GUARD = '54d1baab5166c3ba11930650e73b7381c90e7073acca78d1acdea28e60e8db7e'
IMAGE_TREE = "b8fc027bba65839fa81c44a2477c5a6eafaa0210fc2db94c13dc2d0a6f130338"
RECORDED_TREE = '6c3b426a130b829c14ad2a983536b436043f6f79a1916266bf0c7035c5699ff0'
ACTIVE_TREE = (RECORDED_TREE if RECORDED else IMAGE_TREE if IMAGE_RETEST else ITERATION_TREE if ITERATION_EIGHT else SELECTIVE_TREE if SELECTIVE_EIGHT else FROZEN_TREE if FROZEN_EIGHT else
               RECOVERY_TREE if RECOVERY_EIGHT else REPAIRED_TREE)
ITERATION_DIR = 'HLD_v7_paired_repair' if RECORDED else 'HLD_v7_image_grounding' if IMAGE_RETEST else 'HLD_v7_iteration'
if ROUND_EIGHT:
    ITERATION_DIR = 'HLD_v7_paired_round'
    if 'ROUND_TREE_PIN' not in globals():
        release = read(Path(__file__).resolve().parents[2]/ITERATION_DIR/'verification/source-lock.json')
        check(release['parent']==RECORDED_TREE, 'Round candidate has an unexpected parent')
        ROUND_TREE_PIN = release['candidate']
    check(re.fullmatch(r'[0-9a-f]{64}', ROUND_TREE_PIN) and ROUND_TREE_PIN!=RECORDED_TREE,
          'Round candidate requires a new sealed source tree')
    ACTIVE_TREE = ROUND_TREE_PIN
elif NEXT_EIGHT:
    ACTIVE_TREE = '12eaa10f55faa0e9a46c32848b363912d1425c062ae7a80b38c1317f02a2aab8'
    ITERATION_DIR = 'HLD_v7_paired_next'
elif TRACE25:
    ACTIVE_TREE = 'c4636bb054cdd6a255d2128b02eeee748ced707dd2e43f8d8bfa9a239f251711'
    ITERATION_DIR = 'HLD_v7_trace25'
PRIMARY_ARM = 'hld-old' if FROZEN_EIGHT else 'hld-new'
FIVE = '--extra-five' in sys.argv
SCHEME_JSON = '--scheme-json' in sys.argv
JSON_RECOVERY = SCHEME_JSON or FIVE or REPAIRED
QUOTA_RETRY = '--retry-quota' in sys.argv or SCHEME_JSON
EXPAND = '--expand' in sys.argv or QUOTA_RETRY or FIVE or REPAIRED
EXTRA = '--extra' in sys.argv or EXPAND
REVIEW = '--review' in sys.argv or EXTRA
if REVIEW:
    TARGET = PRIOR.with_name('tb2-hld-v7-review-diagnostic2-20261203')
    TASKS = ['distribution-search', 'db-wal-recovery']
    TRIALS = [('hld-new', task) for task in TASKS]
    METHODS = {'hld-new': 'HLD V7 submission review'}
if EXTRA:
    TARGET = PRIOR.with_name('tb2-hld-v7-review-extra4-20261203')
    TASKS = ['fix-git', 'raman-fitting', 'log-summary-date-ranges', 'prove-plus-comm']
    TRIALS = [('hld-new', task) for task in TASKS]
if EXPAND:
    TARGET = PRIOR.with_name('tb2-hld-v7-review-expand8-20261203')
    TASKS = ['build-cython-ext', 'count-dataset-tokens', 'regex-chess', 'schemelike-metacircular-eval', 'largest-eigenval', 'adaptive-rejection-sampler', 'write-compressor', 'sqlite-with-gcov']
    TRIALS = [('hld-new', task) for task in TASKS]
if QUOTA_RETRY:
    TARGET = PRIOR.with_name('tb2-hld-v7-review-quota-retry4-20261203')
    TASKS = ['regex-chess', 'schemelike-metacircular-eval', 'adaptive-rejection-sampler', 'write-compressor']
    TRIALS = [('hld-new', task) for task in TASKS]
if SCHEME_JSON:
    TARGET = PRIOR.with_name('tb2-hld-v7-review-scheme-json-20261203')
    TASKS = ['schemelike-metacircular-eval']
    TRIALS = [('hld-new', task) for task in TASKS]
if FIVE:
    TARGET = PRIOR.with_name('tb2-hld-v7-review-extra5-20261203')
    TASKS = ['tune-mjcf', 'pytorch-model-cli', 'code-from-image', 'rstan-to-pystan', 'dna-assembly']
    TRIALS = [('hld-new', task) for task in TASKS]
if REPAIRED:
    TARGET = PRIOR.with_name('tb2-hld-v7-review-repaired8-20261203')
    TASKS = ['fix-git', 'rstan-to-pystan', 'schemelike-metacircular-eval', 'write-compressor',
             'db-wal-recovery', 'log-summary-date-ranges', 'prove-plus-comm', 'count-dataset-tokens']
    TRIALS = [('hld-new', task) for task in TASKS]
    METHODS = {'hld-new': 'HLD V7 submission review 5a5e39bf5cfe'}
    if RECOVERY_EIGHT:
        TARGET = PRIOR.with_name('tb2-hld-v7-review-recovery8-20261203')
        METHODS = {'hld-new': 'HLD V7 recovery and review '+ACTIVE_TREE[:12]}
    if FROZEN_EIGHT:
        TARGET = PRIOR.with_name('tb2-hld-v7-frozen-control8-20261203')
        TRIALS = [(PRIMARY_ARM, task) for task in TASKS]
        METHODS = {PRIMARY_ARM: 'HLD V7 frozen '+ACTIVE_TREE[:12]}
    if SELECTIVE_EIGHT:
        TARGET = PRIOR.with_name('tb2-hld-v7-selective8-'+ACTIVE_TREE[:12])
        METHODS = {PRIMARY_ARM: 'HLD V7 selective '+ACTIVE_TREE[:12]}
def selection_identifier(selection):
    return pilot.digest(json.dumps(selection,sort_keys=True,separators=(',',':')).encode())[:12]


if PAIRED_EIGHT:
    if 'PAIRED_CONFIG' in globals():  # Remote SSH entry. The full manifest travels on stdin during prepare.
        TASKS, selection_id = PAIRED_CONFIG
    else:
        selection_path = ('HLD_v7_paired_repair/verification/v7-recorded-selection.json' if RECORDED else
                          'HLD_v7_iteration/verification/tb2-heldout10-selection.json' if HELDOUT_TEN else
                          'HLD_v7_selective/verification/tb2-new8-selection.json')
        PAIRED_SELECTION = read(Path(__file__).resolve().parents[2]/selection_path)
        check(PAIRED_SELECTION['commit']==pilot.COMMIT, 'Unexpected official TB2 commit')
        if IMAGE_RETEST:
            PAIRED_SELECTION = {**PAIRED_SELECTION, 'tasks':[t for t in PAIRED_SELECTION['tasks'] if t['name']=='chess-best-move']}
        if TRACE25:
            archived = {t['name']:t for t in PAIRED_SELECTION['tasks']}
            PAIRED_SELECTION = {**PAIRED_SELECTION,
                'selection':'Eight audited tasks from the 25-task campaign, using archived frozen V7 controls.',
                'tasks':[archived[name] for name in TRACE_TASKS]}
            if NEXT_QUOTA_RETRY:
                PAIRED_SELECTION['selection'] = 'Five provider-quota interruptions from the preceding eight-task candidate campaign.'
        TASKS = [t['name'] for t in PAIRED_SELECTION['tasks']]
        selection_id = selection_identifier(PAIRED_SELECTION)
    if TRACE25:
        check(TASKS == TRACE_TASKS, 'Unexpected trace25 task set or order')
    expected_size = len(TASKS) if RECORDED else 1 if IMAGE_RETEST else 10 if HELDOUT_TEN else 8
    check(0 < expected_size <= 89 and len(TASKS)==len(set(TASKS))==expected_size and
          all(re.fullmatch(r'[a-z0-9][a-z0-9-]*', t) for t in TASKS), 'Invalid TB2 selection')
    arm_order = ('hld-old','hld-new')
    TRIALS = [(arm,task) for i,task in enumerate(TASKS) for arm in (arm_order if i%2==0 else arm_order[::-1])]
    paired_variant='iteration' if ITERATION_EIGHT else 'selective'
    if ITERATION_EIGHT and not (IMAGE_RETEST or HELDOUT_TEN or RECORDED):
        check(selection_id=='3e7f24f4f393', 'Expected the exact preceding paired task selection')
    METHODS = {'hld-old':'HLD V7 frozen '+FROZEN_TREE[:12], 'hld-new':f'HLD V7 {paired_variant} '+ACTIVE_TREE[:12]}
    TARGET = PRIOR.with_name(f'tb2-hld-v7-{paired_variant}-paired{len(TASKS)}-{ACTIVE_TREE[:12]}-{selection_id}')
if HELDOUT_QUOTA_RETRY:
    QUOTA_PARENT = TARGET
    TARGET = TARGET.with_name(TARGET.name+'-quota-retry1')
if IMAGE_RETEST:
    TRIALS = [('hld-new',TASKS[0])]
    METHODS = {'hld-new':'HLD V7 image verification '+ACTIVE_TREE[:12]}
    TARGET = PRIOR.with_name(f'tb2-hld-v7-image-retest-{ACTIVE_TREE[:12]}-{selection_id}')
if RECORDED:
    TRIALS = [('hld-new', task) for task in TASKS]
    METHODS = {'hld-new':'HLD V7 paired repair '+ACTIVE_TREE[:12]}
    TARGET = PRIOR.with_name(f'tb2-hld-v7-repair-recorded{len(TASKS)}-{ACTIVE_TREE[:12]}-{selection_id}')
    if TRACE25:
        variant = 'paired-round' if ROUND_EIGHT else 'paired-next' if NEXT_EIGHT else 'trace25'
        METHODS = {'hld-new':'HLD V7 '+variant+' '+ACTIVE_TREE[:12]}
        TARGET = PRIOR.with_name(f'tb2-hld-v7-{variant}-eight-{ACTIVE_TREE[:12]}-{selection_id}')
        if NEXT_QUOTA_RETRY:
            QUOTA_PARENT = PRIOR.with_name('tb2-hld-v7-paired-next-eight-12eaa10f55fa-9741744785ec')
            TARGET = QUOTA_PARENT.with_name(QUOTA_PARENT.name+'-quota-retry5')
SIZE = len(TRIALS)
CONCURRENCY = 1 if IMAGE_RETEST else 8 if PAIRED_EIGHT else SIZE if EXPAND else (2 if EXTRA else SIZE)
BUDGET = SIZE * 20


def local_data(allowed_changes):
    here = Path(__file__).resolve().parent
    workspace = here.parents[1]
    pilot.REQUIRED = set(eight.MODULES)
    base = pilot.local_bundle()
    sources = {}
    def tree(files):
        return pilot.digest(json.dumps(files,sort_keys=True,separators=(',',':')).encode())
    if FROZEN_EIGHT:
        check(not allowed_changes and tree(base['frozen'])==FROZEN_TREE, 'Frozen V7 manifest drift')
    folders = {'hld-old':workspace / 'HLD_cli/.runtime/historical-baseline/src',
               'hld-new':workspace / ('HLD_v7_review/src' if REVIEW else 'HLD_v7_revision/src')}
    if SELECTIVE_EIGHT:
        folders['hld-new'] = workspace / (ITERATION_DIR if ITERATION_EIGHT else 'HLD_v7_selective') / 'src'
    for arm in METHODS:
        folder = folders[arm]
        values = {p.name:pilot.pack(p) for p in folder.glob('*.mjs')}
        hashes = {n:pilot.digest(base64.b64decode(b)) for n,b in values.items()}
        check(base['frozen'].keys() <= hashes.keys(), 'Source file missing from '+arm)
        if arm == 'hld-new':
            reference = base['frozen'] if REVIEW else base['hashes']
            changed = {n for n in hashes.keys() | reference.keys() if hashes.get(n) != reference.get(n)}
            check(changed == set(allowed_changes), f'Unexpected source delta: {sorted(changed)}')
            if REVIEW:
                manifest=read(folder.parent/'verification/source-lock.json')
                if ITERATION_EIGHT:
                    parent_tree = RECORDED_TREE if TRACE25 else ITERATION_TREE if IMAGE_RETEST or RECORDED else SELECTIVE_TREE
                    check(manifest['parent']==parent_tree, 'Iteration manifest does not derive from the selected release')
                expected_tree = ACTIVE_TREE if REPAIRED else 'cbb063285c22c66a3345d0b58849a6db630c1aeab8cde5b9f25fa09845a0494b'
                check(manifest['files']==hashes and manifest['candidate']==tree(hashes)==expected_tree, 'Candidate manifest drift')
                check(manifest['frozen']==tree(reference)==FROZEN_TREE, 'Frozen V7 manifest drift')
        else:
            check(hashes == base['frozen'], 'Frozen baseline source drift')
        entry_modules = {'plugin.mjs', 'full-integration.mjs'}
        if FROZEN_EIGHT or (PAIRED_EIGHT and arm=='hld-old'):
            entry_modules.add('full-task.mjs')
        modules = sorted(entry_modules |
                         {n for n in hashes if hashes[n] != base['frozen'].get(n)})
        hook = base64.b64decode(base['hook']).decode()
        hook = once(hook, "['plugin.mjs', 'full-task.mjs', 'outcome-recovery.mjs']", json.dumps(modules))
        sources[arm] = dict(source=values, hashes=hashes, modules=modules, hook=base64.b64encode(hook.encode()).decode())
    if PAIRED_EIGHT:
        selection = PAIRED_SELECTION
    elif REPAIRED:
        selections = [read(here / f'tb2-{name}-selection.json') for name in ('critic8','review-expand8','review-extra5')]
        check(all(s['commit']==pilot.COMMIT for s in selections), 'Official selection revision mismatch')
        by_name = {t['name']:t for s in selections for t in s['tasks']}
        selection = dict(commit=pilot.COMMIT, selection='Four repaired diagnostic cases and four previously passing control cases.',
                         tasks=[by_name[name] for name in TASKS])
    else:
        selection = read(here / ('tb2-review-extra5-selection.json' if FIVE else ('tb2-review-expand8-selection.json' if EXPAND else 'tb2-critic8-selection.json')))
        selection['tasks'] = [t for t in selection['tasks'] if t['name'] in TASKS]
    check([t['name'] for t in selection['tasks']] == TASKS, 'Official task set mismatch')
    if JSON_RECOVERY:
        folder=workspace/'HLD_v7_review/verification/scheme-protocol'
        base['guard_patch']={k:pilot.pack(folder/n) for k,n in [('before','original-provider-guard.mjs'),('after','provider-guard.mjs')]}
        if ITERATION_EIGHT:
            guard=workspace/'HLD_v7_iteration/verification/transport/provider-guard.mjs'
            base['guard_patch']['after']=pilot.pack(guard)
            check(pilot.digest(base64.b64decode(base['guard_patch']['after']))==ITERATION_GUARD,'Iteration provider guard drift')
    return {**({'native_limit':pilot.pack(here/'tb2_native_limit.py')} if RECOVERY_EIGHT else {}),
            **({'guard_patch':base['guard_patch']} if JSON_RECOVERY else {}), **{k:base[k] for k in ('overlay','context','frozen')}, 'arms':sources,'selection':selection,
            'hashes':sources[PRIMARY_ARM]['hashes']}


def clone_infrastructure(root):
    for name, expected in read(PRIOR/'ready.json')['files'].items():
        if not (name.endswith('.py') or name in ('python-runtime.tar.gz','verifier-deps.tar.gz')):
            continue
        check(pilot.file_hash(PRIOR/name)==expected, 'Infrastructure drift: '+name)
        shutil.copy2(PRIOR/name, root/name)
    (root/'venv').symlink_to((PRIOR/'venv').resolve(), target_is_directory=True)


@lru_cache(maxsize=None)
def recorded_sources(campaign):
    lock=read(campaign/'algorithm-source-lock.json')
    files=lock['arms']['hld-old'].get('sources')
    if files is None:
        # The earlier paired harness signed both source trees at the top level
        # and executed the control from hld-old/src inside the common archive.
        files=lock['sources']['hld-old']
        archived={}
        with tarfile.open(campaign/'runtime-final.tar.gz',mode='r|gz') as bundle:
            for entry in bundle:
                if entry.isfile() and re.fullmatch(r'hld-old/src/[^/]+\.mjs',entry.name):
                    name=entry.name.rsplit('/',1)[1]
                    check(name not in archived,'Duplicate archived source: '+name)
                    archived[name]=pilot.digest(bundle.extractfile(entry).read())
        check(archived==files,'Frozen modules in the common runtime changed: '+campaign.name)
    check(pilot.digest(json.dumps(files,sort_keys=True,separators=(',',':')).encode())==FROZEN_TREE,
          'Archived V7 tree mismatch: '+campaign.name)
    return files


def verify_recorded_control(task):
    baseline=task['baseline']
    name=task['name']
    check(re.fullmatch(r'[\w.-]+',baseline['campaign']) and baseline['campaign'] not in ('.','..'), 'Invalid comparator campaign')
    campaign=PRIOR.parent/baseline['campaign']
    trial=Path(baseline['trial']).resolve()
    official=Path(baseline['official_result']).resolve()
    check(trial.is_relative_to((campaign/'jobs').resolve()) and official.is_relative_to(campaign.resolve()),
          'Unexpected V7 comparator path: '+name)
    jobs=read(campaign/'health.json')['rows']
    check(any(r['arm']=='hld-old' and r['task']==name and r['job']==trial.parent.name for r in jobs),
          'Missing archived V7 trial: '+name)
    check(pilot.file_hash(official)==baseline['result_sha256'] and
          pilot.file_hash(trial/'agent/live/shared-state.json')==baseline['usage_sha256'], 'V7 receipt drift: '+name)
    score=read(official)
    if baseline['score_kind']=='official_rescore':
        check(score['state']=='finished' and score['original_trial']==str(trial) and score['model_calls']==0,
              'Regrade does not match the original V7 submission: '+name)
        reward=score['reward']
    else:
        check(baseline['score_kind']=='harbor_result' and official==trial/'result.json','Invalid official receipt: '+name)
        reward=score['verifier_result']['rewards']['reward']
    check(reward in (0,1) and reward==baseline['reward'] and read(trial/'agent/live/shared-state.json')['requests']>0,
          'Missing scored V7 solution: '+name)
    files=recorded_sources(campaign)
    live=trial/'agent/live'
    if (live/'loaded-candidate.json').exists():
        proof=read(live/'loaded-candidate.json')
        check(proof.get('loaded') and all(files.get(k)==v for k,v in proof['loaded'].items()),
              'Archived loaded module mismatch: '+name)
    else:
        identity=read(live/'algorithm-identity.json')
        check(identity['arm']=='hld-old' and identity['source_sha256']==files['full-integration.mjs'],
              'Archived control entrypoint mismatch: '+name)
    check(baseline['source_tree']==FROZEN_TREE,'Unexpected archived source version: '+name)
    check(read(campaign/'tasks.json')['commit']==pilot.COMMIT,'Archived benchmark revision mismatch: '+name)
    profile=read(campaign/'budget-profile.json')
    check(all(profile.get(k)==v for k,v in pilot.PROFILE.items()),'Archived model, endpoint or budget mismatch: '+name)


def stage_paired_tasks(root, selection):
    """Seal the shared task inputs independently of any historical solver attempt."""
    check(selection_identifier(selection)==selection_id and selection['commit']==pilot.COMMIT and
          [t['name'] for t in selection['tasks']]==TASKS, 'Transported task selection differs from the paired manifest')
    deps=root/'dependencies'
    files, specs, reserves={}, [], {}
    for task in selection['tasks']:
        name=task['name']
        check(re.fullmatch(r'[\w.-]+',task['campaign']) and task['campaign'] not in ('.','..'), 'Invalid task source')
        parent=PRIOR.parent/task['campaign']
        index=read(parent/'tasks.json')
        check(index['commit']==pilot.COMMIT, 'Official task revision drift: '+name)
        matches=[t for t in index['tasks'] if t['name']==name]
        check(len(matches)==1, 'Expected one official spec: '+name)
        spec=matches[0]
        specs.append(spec)
        if RECORDED:
            verify_recorded_control(task)
        if HELDOUT_TEN or (RECORDED and spec['environment'].get('docker_image')):
            source_digest=task.get('source_digest')
            check(spec['environment']['docker_image']==task['image'] and
                re.fullmatch(r'sha256:[0-9a-f]{64}',task['image_id']) and
                ((RECORDED and not source_digest) or re.fullmatch(r'sha256:[0-9a-f]{64}',source_digest or '')),
                'Task image pin mismatch: '+name)
            image_cache=root/'image-cache'/name
            image_cache.mkdir(parents=True)
            if source_digest:
                save(image_cache/'source.json',dict(image=task['image'],digest=source_digest))
            save(image_cache/'expected.json',dict(image_id=task['image_id']))
        relative='official/tasks/'+name
        source=parent/'dependencies'
        shutil.copytree(source/relative,deps/relative)
        expected={k:v for k,v in read(source/'ready.json')['files'].items() if k.startswith(relative+'/')}
        actual={p.relative_to(deps).as_posix():pilot.file_hash(p) for p in (deps/relative).rglob('*') if p.is_file()}
        check(actual==expected and actual[relative+'/instruction.md']==task['instruction_sha256'], 'Task seal drift: '+name)
        files.update(actual)
        cache=root/'dependency-cache'/name
        cache.mkdir(parents=True)
        for filename in ('ready.json','dependencies.tar'):
            shutil.copy2(parent/'dependency-cache'/name/filename,cache/filename)
        check(pilot.file_hash(cache/'ready.json')==task['cache_manifest_sha256'] and
              pilot.file_hash(cache/'dependencies.tar')==task['cache_archive_sha256']==read(cache/'ready.json')['archive_sha256'],
              'Dependency cache drift: '+name)
        size=re.fullmatch(r'(\d+)G',spec['environment']['storage'])
        check(size is not None, 'Unknown task storage unit: '+name)
        reserves[name]=(int(size[1])+1)*2**30+eight.runtime_bytes(cache/'dependencies.tar')
    shutil.copy2(PRIOR/'dependencies/network_proxy.py',deps/'network_proxy.py')
    files['network_proxy.py']=pilot.file_hash(deps/'network_proxy.py')
    check(files['network_proxy.py']==read(PRIOR/'dependencies/ready.json')['files']['network_proxy.py'],'Proxy drift')
    save(deps/'ready.json',dict(commit=pilot.COMMIT,files=files))
    save(root/'tasks.json',dict(benchmark='Terminal-Bench 2.0',commit=pilot.COMMIT,population=89,tasks=specs))
    return reserves


def prepare(data):
    root = pilot.ROOT
    root.mkdir()
    clone_infrastructure(root)
    if HELDOUT_TEN or RECORDED:
        eight.patch_file(root/'image_readiness.py', [
            ('previous = read(folder / "ready.json")', 'previous = read(folder / "ready.json") or read(folder / "expected.json")'),
            ('result = previous or dict(task=task', 'result = read(folder / "ready.json") or dict(task=task')])
    if RECORDED:
        eight.patch_file(root/'image_readiness.py',[('        if not pin:\n            last = None',
            '        if not pin and previous:\n            raise RuntimeError("Archived image unavailable locally and no archived pull digest: " + task)\n        if not pin:\n            last = None')])
    if QUOTA_RETRY:
        prior = PRIOR.with_name('tb2-hld-v7-review-quota-retry4-20261203' if SCHEME_JSON else 'tb2-hld-v7-review-expand8-20261203')
        old = read(prior/'health.json')
        selected = [r for r in old['rows'] if r['task'] in TASKS]
        check((SCHEME_JSON or old['state']=='finished') and len(selected)==len(TASKS), 'Previous retry selection not complete')
        check(all(((r.get('result') or {}).get('provider',{}).get('reason')=='invalid_tool_json' if SCHEME_JSON else (r.get('result') or {}).get('budget_stop',{}).get('reason')=='usage_unavailable') for r in selected), 'Unexpected retry selection')
        save(root/'retry-authorization.json',dict(reason=('User authorizes Scheme JSON format recovery and independent rerun' if SCHEME_JSON else 'User reports account credit restored and authorizes rerun of interrupted tasks'), previous_campaign=str(prior), tasks=TASKS, preserve_previous_results=True, attempts_per_task=1))
    reserves = (stage_paired_tasks if PAIRED_EIGHT else eight.stage_tasks)(root, data['selection'])
    locks = {}
    for arm, spec in data['arms'].items():
        pilot.CANDIDATE = METHODS[arm]
        pilot.build_runtime({**data, **spec})
        locks[arm] = {**read(root/'algorithm-source-lock.json'), 'modules':spec['modules']}
        if JSON_RECOVERY:
            patch=data['guard_patch']
            before=base64.b64decode(patch['before'])
            after=base64.b64decode(patch['after'])
            if ITERATION_EIGHT:
                check(pilot.digest(after)==ITERATION_GUARD,'Transported provider guard drift')
            original=root/'runtime-final.tar.gz'
            temporary=root/'runtime-guard-patched.tar.gz'
            with tarfile.open(original) as source, tarfile.open(temporary,'w:gz',compresslevel=2) as target:
                found=False
                for member in source:
                    if member.name=='kz/provider-guard.mjs':
                        check(source.extractfile(member).read()==before,'Guard baseline drift')
                        changed=copy.copy(member);changed.size=len(after)
                        target.addfile(changed,io.BytesIO(after));found=True
                    else:
                        target.addfile(member,source.extractfile(member) if member.isfile() else None)
                check(found,'Missing provider guard')
            temporary.replace(original)
            save(root/'protocol-recovery-lock.json',dict(before=pilot.digest(before),after=pilot.digest(after),
                 kind='bounded JSON correction within original three-attempt allowance'))
        (root/'runtime-final.tar.gz').rename(root/(arm+'.tar.gz'))
    # Pilot's checked launcher verifies the candidate tree again immediately before launch.
    save(root/'algorithm-source-lock.json', {**locks[PRIMARY_ARM], 'arms':locks})
    amount = max(eight.runtime_bytes(root/(a+'.tar.gz')) for a in METHODS)
    amount += sum(eight.runtime_bytes(root/n) for n in ('python-runtime.tar.gz','verifier-deps.tar.gz'))
    save(root/'disk-reservations.json',{t:s+amount for t,s in reserves.items()})
    prefix='tb2-iteration-' if ITERATION_EIGHT else 'tb2-review-' if REVIEW else 'tb2-revision-'
    rows=[dict(task=task,arm=arm,stage='first',job=prefix+arm+'-'+task,state='pending') for arm,task in TRIALS]
    save(root/'claimed-pending.json',dict(rows=rows))
    opts=dict(pilot.OPTS, task_count=len(TASKS),trial_count=SIZE,concurrency=CONCURRENCY,campaign_cny=BUDGET)
    save(root/'experiment.json',opts)
    profile=read(PRIOR/'budget-profile.json')
    check(all(profile.get(k)==v for k,v in pilot.PROFILE.items()), 'Budget or model drift')
    profile.update(campaign_limit_microcny=BUDGET*1_000_000,jobs=[r['job'] for r in rows])
    save(root/'budget-profile.json',profile)
    protocol=read(PRIOR/'protocol.json')
    check(protocol['commit']==pilot.COMMIT and protocol['temperature']==0 and protocol['thinking'] is False,'Protocol drift')
    protocol.update(arms=list(METHODS.values()),source_by_arm=METHODS,selection=TASKS,
                    total_trials=SIZE,max_trials_with_retry=SIZE,paired_tasks=len(TASKS),concurrency={'total':CONCURRENCY},
                    comparison=('Eight additional tasks outside the prior six. Historical model settings are recorded per task; monetary budgets differ and unknown historical usage is flagged.' if EXPAND else 'Extra four diagnostic tasks. Git has a same-budget archived V7 control; other archived controls may use 8 CNY, as specified in historical-control.json.' if EXTRA else 'Same-budget historical V7 on distribution and WAL. Raman, when included, has a contemporaneous 20 CNY control.'),
                    historical_exposure='Selected tasks were used in prior diagnostic analysis.',experiment=opts)
    protocol['budget']['campaign_cny']=BUDGET
    if REPAIRED:
        protocol.update(candidate_source_tree=ACTIVE_TREE,
                        comparison='One repaired trial per task versus the matching archived V7 and prior review trials. Some historical controls have different monetary budgets.')
    if FROZEN_EIGHT:
        protocol['comparison']='Same-environment frozen V7 control for tb2-hld-v7-review-recovery8-20261203.'
    if PAIRED_EIGHT:
        protocol.update(comparison='Contemporaneous paired comparison on eight additional tasks, one official trial per method and task.',
                        source_trees={'hld-old':FROZEN_TREE,'hld-new':ACTIVE_TREE},
                        concurrency={'total':CONCURRENCY,'per_method':CONCURRENCY//2},
                        historical_exposure=data['selection'].get('selection','Additional tasks for paired testing.'))
        if ITERATION_EIGHT:
            protocol.update(comparison='Fresh paired replication of the previous eight tasks using the iteration candidate and frozen V7.',
                            historical_exposure='Traces from the previous paired run informed the candidate changes.',
                            shared_provider_guard_sha256=ITERATION_GUARD)
    if HELDOUT_TEN:
        protocol.update(comparison='Ten new paired tasks with iteration and frozen V7.',
                        historical_exposure=data['selection']['selection'])
    if RECORDED:
        protocol.update(comparison='One candidate trial per task against a scored, archived frozen V7 control.',
                        historical_exposure=data['selection'].get('selection'),paired_tasks=0,
                        source_trees={'hld-new':ACTIVE_TREE},concurrency={'total':CONCURRENCY,'per_method':CONCURRENCY})
    if IMAGE_RETEST:
        protocol.update(comparison='One fresh candidate trial against archived chess results.',
                        paired_tasks=0,source_trees={'hld-new':ACTIVE_TREE},
                        concurrency={'total':CONCURRENCY,'per_method':CONCURRENCY})
    save(root/'protocol.json',protocol)
    save(root/'historical-control.json',data['selection'])
    experiment=(root/'experiment.py').read_text().split('EXPECTED=')[0]
    experiment=once(experiment,"list(zip(TASKS,['hld-old']*8,['first']*8))",
                     repr([(t,a,'first') for a,t in TRIALS]))
    (root/'experiment.py').write_text(experiment+f'EXPECTED={opts!r}\nTASKS={TASKS!r}\n')
    eight.patch_file(root/'host_agent.py',[("ROOT/'runtime-final.tar.gz'", "ROOT/(self.source_arm+'.tar.gz')")])
    eight.patch_file(root/'agents.py',[
        ('Recuris=HLD\nOfflineRecuris=OfflineHLD',
         """HLD.source_arm='hld-old'
class Recuris(HLD):
 source_arm='hld-new'
 @staticmethod
 def name(): return 'hld-v7-revision'
class OfflineRecuris(OfflineHLD):
 source_arm='hld-new'"""),
        ('hld-v7-critic-requirements','hld-v7-frozen-control')])
    eight.patch_file(root/'entry_probe.py',[
        ("(root/'algorithm-source-lock.json').read_text())","(root/'algorithm-source-lock.json').read_text())['arms'][agent.source_arm]"),
        (repr(eight.MODULES), "lock['modules']")])
    if PAIRED_EIGHT:
        eight.patch_file(root/'entry_probe.py',[("and json.loads(proof.stdout)['loaded']==",
            "and json.loads(proof.stdout)['method']==lock['method'] and json.loads(proof.stdout)['loaded']==")])
    per_arm_limit=CONCURRENCY//2 if PAIRED_EIGHT and len(METHODS)>1 else CONCURRENCY
    eight.patch_file(root/'queue_policy.py', [('sum(busy.values())>=8',f'sum(busy.values())>={CONCURRENCY}'),("busy[r['arm']]<8",f"busy[r['arm']]<{per_arm_limit}")])
    eight.patch_file(root/'tb_capacity_policy.py',[('len(active)>=8',f'len(active)>={CONCURRENCY}')])
    if REVIEW:
        eight.patch_file(root/'agents.py',[('hld-v7-revision','hld-v7-submission-review')])
    body=(root/'campaign.py').read_text()
    if RECOVERY_EIGHT:
        (root/'tb2_native_limit.py').write_bytes(base64.b64decode(data['native_limit'],validate=True))
        body=once(body,"    out['budget_stop']=local_stop",
                  "    if not local_stop:\n"
                  "        from tb2_native_limit import native_limit\n"
                  "        local_stop=native_limit(live,exit_valid,ex,usage,read(ROOT/'budget-profile.json')) or {}\n"
                  "    out['budget_stop']=local_stop")
    with socket.socket() as p,socket.socket() as b:
        p.bind(('0.0.0.0',0)); b.bind(('0.0.0.0',0))
        for pattern,new in [(r'(?m)^PORT=\d+$',f'PORT={p.getsockname()[1]}'),
                            (r'BudgetService\(ROOT,port=\d+\)',f'BudgetService(ROOT,port={b.getsockname()[1]})')]:
            body,count=re.subn(pattern,new,body);check(count==1,'Unexpected port binding')
    body=once(body,'if len(active)>=8:break',f'if len(active)>={CONCURRENCY}:break')
    body=once(body,'total_trials=8,retry_batches=0,total_concurrency=8',f'total_trials={SIZE},retry_batches=0,total_concurrency={CONCURRENCY}')
    (root/'campaign.py').write_text(body)
    if IMAGE_RETEST or RECORDED:
        verify_paired(root)
    if RECORDED:
        reference=PRIOR.with_name('tb2-hld-v7-iteration-paired10-'+ITERATION_TREE[:12]+'-c631eb8533e1-quota-retry1')
        for name in ('protocol-recovery-lock.json','tb2_native_limit.py','python-runtime.tar.gz','verifier-deps.tar.gz','host_agent.py','entry_probe.py'):
            check(pilot.file_hash(root/name)==pilot.file_hash(reference/name),'Current environment drift: '+name)
        prior_profile=read(reference/'budget-profile.json')
        check({k:v for k,v in prior_profile.items() if k not in ('jobs','campaign_limit_microcny')}==
              {k:v for k,v in profile.items() if k not in ('jobs','campaign_limit_microcny')},'Current solver model or resource limit drift')
        subprocess.run([str(root/'venv/bin/python'),'-B','-c',
            "import json; from tb_capacity_policy import choose; rows=json.load(open('claimed-pending.json'))['rows']; "
            f"assert len(rows)=={SIZE} and all(r['arm']=='hld-new' for r in rows); "
            f"assert len(choose(rows,[],[]))==min({SIZE},{CONCURRENCY}); "
            f"assert not choose(rows,['hld-new']*{CONCURRENCY},[])"],cwd=root,check=True)
    if PAIRED_EIGHT and not (IMAGE_RETEST or RECORDED):
        with tarfile.open(root/'hld-old.tar.gz') as control, tarfile.open(root/'hld-new.tar.gz') as candidate:
            shared=('kz/container-run.mjs','kz/provider-guard.mjs','kz/.runtime/hld-old.patch.yml','kz/.runtime/hld-new-context.patch.yml')
            for name in shared:
                check(control.extractfile(name).read()==candidate.extractfile(name).read(), 'Paired runtime drift: '+name)
        verify_paired(root)
        if HELDOUT_TEN:
            prior=PRIOR.with_name(f'tb2-hld-v7-iteration-paired8-{ITERATION_TREE[:12]}-3e7f24f4f393')
            check(read(prior/'algorithm-source-lock.json')['arms']==locks, 'Historical source drift')
            for name in ('protocol-recovery-lock.json','tb2_native_limit.py','python-runtime.tar.gz','verifier-deps.tar.gz'):
                check(pilot.file_hash(root/name)==pilot.file_hash(prior/name), 'Runtime drift: '+name)
        if ITERATION_EIGHT and not HELDOUT_TEN:
            prior=PRIOR.with_name(f'tb2-hld-v7-selective-paired8-{SELECTIVE_TREE[:12]}-{selection_id}')
            baseline=read(prior/'algorithm-source-lock.json')['arms']['hld-old']
            check(baseline==locks['hld-old'], 'Frozen control changed since previous paired run')
            equal_files=['experiment.json','historical-control.json','tasks.json','dependencies/ready.json',
                         'tb2_native_limit.py','python-runtime.tar.gz','verifier-deps.tar.gz']
            for name in equal_files:
                check(pilot.file_hash(root/name)==pilot.file_hash(prior/name), 'Previous paired input drift: '+name)
            prior_profile=read(prior/'budget-profile.json')
            check({k:v for k,v in prior_profile.items() if k!='jobs'}=={k:v for k,v in profile.items() if k!='jobs'},
                  'Previous paired budget profile drift')
            previous_guard=read(prior/'protocol-recovery-lock.json')
            shared_guard=read(root/'protocol-recovery-lock.json')
            check(shared_guard['before']==previous_guard['before'] and shared_guard['after']==ITERATION_GUARD,
                  'Common provider guard provenance mismatch')
            save(root/'same-environment.json',dict(previous_campaign=prior.name,source_tree_by_arm=protocol['source_trees'],
                 identical_inputs=equal_files,identical_budget_except_job_names=True,paid_retries=0,
                 guard_change_both_arms=dict(previous=previous_guard['after'],current=ITERATION_GUARD)))
        subprocess.run([str(root/'venv/bin/python'),'-B','-c',
            "from tb_capacity_policy import choose; import json; from collections import Counter; "
            "rows=json.load(open('claimed-pending.json'))['rows']; arms=('hld-old','hld-new'); "
            f"assert len(rows)=={SIZE} and len({{r['job'] for r in rows}})=={SIZE}; "
            "assert Counter(r['arm'] for r in choose(rows,[],[]))==dict.fromkeys(arms,4); "
            "assert not choose(rows,list(arms)*4,[]); "
            "assert all(r['arm']=='hld-old' for r in choose(rows,['hld-new']*4,[]))"],cwd=root,check=True)
    check('if row[\'arm\']==\'hld-old\' else \'Recuris\'' in body, 'Unexpected Harbor role routing')
    subprocess.run([str(root/'venv/bin/python'),'-B','-c',
        "from agents import HLD,Recuris,OfflineHLD,OfflineRecuris; "
        "assert [a.source_arm for a in (HLD,OfflineHLD,Recuris,OfflineRecuris)]==['hld-old','hld-old','hld-new','hld-new']; "
        "assert all(a.arm=='hld-old' for a in (HLD,Recuris,OfflineHLD,OfflineRecuris))"],cwd=root,check=True)
    if FROZEN_EIGHT:
        paired=PRIOR.with_name('tb2-hld-v7-review-recovery8-20261203')
        for name in ('experiment.json','tasks.json','historical-control.json',
                     'protocol-recovery-lock.json','tb2_native_limit.py','python-runtime.tar.gz','verifier-deps.tar.gz',
                     'dependencies/ready.json','host_agent.py','entry_probe.py','tb_capacity_policy.py'):
            check(pilot.file_hash(root/name)==pilot.file_hash(paired/name), 'Paired environment drift: '+name)
        for name, excluded in [('budget-profile.json',{'jobs'}),
                               ('protocol.json',{'arms','source_by_arm','comparison','candidate_source_tree'})]:
            previous=read(paired/name)
            if name=='protocol.json':
                check(previous['candidate_source_tree']==RECOVERY_TREE, 'Wrong paired candidate')
            current=read(root/name)
            check({k:v for k,v in current.items() if k not in excluded}==
                  {k:v for k,v in previous.items() if k not in excluded}, 'Paired settings drift: '+name)
        with tarfile.open(root/'hld-old.tar.gz') as control, tarfile.open(paired/'hld-new.tar.gz') as candidate:
            for name in ('kz/container-run.mjs','kz/provider-guard.mjs','kz/.runtime/hld-old.patch.yml',
                         'kz/.runtime/hld-new-context.patch.yml'):
                check(control.extractfile(name).read()==candidate.extractfile(name).read(), 'Paired runtime drift: '+name)
        save(root/'same-environment.json',dict(paired_campaign=str(paired),paired_source_tree=RECOVERY_TREE,
             source_tree=FROZEN_TREE,checked=True,experiment=opts,task_names=TASKS))
    save(root/'ready.json',dict(passed=True,files={p.name:pilot.file_hash(p) for p in root.iterdir() if p.is_file()}))


def verify_paired(root):
    locks=read(root/'algorithm-source-lock.json')['arms']
    check(set(locks)==set(METHODS),'Missing paired source lock')
    for arm,tree in [('hld-old',FROZEN_TREE),('hld-new',ACTIVE_TREE)]:
        if arm not in METHODS:
            continue
        lock=locks[arm]
        check(lock['method']==METHODS[arm] and pilot.digest(json.dumps(lock['sources'],sort_keys=True,
              separators=(',',':')).encode())==tree, 'Paired source lock drift: '+arm)
    rows=read(root/'claimed-pending.json')['rows']
    check([(r['arm'],r['task']) for r in rows]==TRIALS and len({r['job'] for r in rows})==SIZE, 'Paired job mismatch')
    profile=read(root/'budget-profile.json')
    check(all(profile.get(k)==v for k,v in pilot.PROFILE.items()) and profile['campaign_limit_microcny']==BUDGET*1_000_000
          and profile['jobs']==[r['job'] for r in rows], 'Paired budget mismatch')
    check(selection_identifier(read(root/'historical-control.json'))==selection_id, 'Prepared paired selection changed')
    if ROUND_EIGHT:
        reference = PRIOR.with_name('tb2-hld-v7-paired-next-eight-12eaa10f55fa-9741744785ec')
        for name in ('experiment.json','budget-profile.json','tasks.json','historical-control.json',
                     'dependencies/ready.json','protocol-recovery-lock.json','tb2_native_limit.py',
                     'python-runtime.tar.gz','verifier-deps.tar.gz'):
            check(pilot.file_hash(root/name)==pilot.file_hash(reference/name), 'Round environment drift: '+name)
        previous = read(reference/'protocol.json')
        current = read(root/'protocol.json')
        identities = {'arms','source_by_arm','candidate_source_tree','source_trees'}
        check({k:v for k,v in previous.items() if k not in identities}==
              {k:v for k,v in current.items() if k not in identities}, 'Round protocol drift')


def verify_heldout_quota_retry():
    previous=read(QUOTA_PARENT/'health.json')
    rows=previous['rows']
    check(previous['state']=='finished' and [(r['arm'],r['task']) for r in rows]==TRIALS,
          'Original quota batch still active or does not match the sealed trial list')
    check(all(r['state']=='engineering_failure' and r['result']['provider'].get('reason')=='provider_quota'
              and r['result']['actual_http_attempts']==1 and r['result']['tools']==0
              for r in rows), 'Retry selection includes a trial with a different outcome')
    check(read(QUOTA_PARENT/'algorithm-source-lock.json')==read(TARGET/'algorithm-source-lock.json'),
          'Retry would change source versions')


def verify_next_quota_retry():
    parent = read(QUOTA_PARENT/'health.json')
    check(parent['state']=='finished', 'Parent campaign still active')
    interrupted = [r for r in parent['rows'] if r['state']=='engineering_failure'
                   and r['result']['provider'].get('reason')=='provider_quota'
                   and r['result']['provider'].get('status')==429]
    check([(r['arm'],r['task']) for r in interrupted]==TRIALS, 'Original 429 receipts differ from the requested five')
    for name in ('algorithm-source-lock.json','protocol-recovery-lock.json','python-runtime.tar.gz','verifier-deps.tar.gz'):
        check(pilot.file_hash(QUOTA_PARENT/name)==pilot.file_hash(TARGET/name), 'Retry input drift: '+name)
    previous = read(QUOTA_PARENT/'budget-profile.json')
    current = read(TARGET/'budget-profile.json')
    check(all(current[k]==v for k,v in previous.items() if k not in ('jobs','campaign_limit_microcny')), 'Retry budget profile drift')
    save(TARGET/'retry-authorization.json',dict(previous_campaign=QUOTA_PARENT.name,
         reason='User authorized fresh trials after restoring provider credit',attempts_per_task=1,
         previous_attempts={r['task']:r['attempt_id'] for r in interrupted}))


def status():
    health=read(TARGET/'health.json')
    locks=read(TARGET/'algorithm-source-lock.json')['arms']
    rows=[]
    for job in health['rows']:
        arm=job['arm']
        result=job.get('result') or {}
        row={'task':job['task'],'method':METHODS[arm],'state':job['state'],
             'preflight':job.get('preflight_ok',False),'reward':None,
             'engineering_clean':result.get('engineering_clean'),'stopped':result.get('budget_stop')}
        rows.append(row)
        lives=list((TARGET/'jobs'/job['job']).glob('*/agent/live'))
        if len(lives)!=1: continue
        live=lives[0]
        try:
            proof=read(live/'loaded-candidate.json')
            expected=locks[arm]
            row['source_verified']=(proof['method']==expected['method'] and
                                    proof['loaded']=={n:expected['sources'][n] for n in expected['modules']})
            u=read(live/'shared-state.json')
            row.update(requests=u['requests'], tools=u['tools'], unknown=u['unknownUsageRequests'],
                       tokens=sum(u[k] for k in ('inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens')))
        except (OSError,ValueError,KeyError):
            pass
        out=live.parent.parent/'result.json'
        if out.exists():
            doc=read(out)
            row['reward']=((doc.get('verifier_result') or {}).get('rewards') or {}).get('reward')
        events=Counter()
        for audit in (live/'kz').glob('*.jsonl'):
            try:
                stream=audit.open(errors='replace')
            except (PermissionError, FileNotFoundError):
                # During execution the original task user may own the private journal.
                continue
            with stream as f:
                for line in f:
                    try: e=json.loads(line)
                    except ValueError: continue
                    if e.get('event') in ('critic_unavailable','completion_review','critic_protocol_error','outcome_recovery_notice','semantic_route_switched'):
                        events[e['event']]+=1
        row['events']=dict(events)
    return dict(checked_utc=datetime.now(timezone.utc).isoformat(),state=health['state'],rows=rows,
                spending={k:v for k,v in health.get('spending',{}).items() if k.endswith('microcny')})


def terminal_evidence():
    report=status()
    with sqlite3.connect((TARGET/'spending.sqlite').as_uri()+'?mode=ro',uri=True) as db:
        ledger={(job,state):amount for job,state,amount in db.execute(
            """SELECT job,state,SUM(CASE WHEN state='settled' THEN actual ELSE reserved END)
               FROM calls GROUP BY job,state""")}
    for row,job in zip(report['rows'],read(TARGET/'health.json')['rows']):
        row['cost_microcny']={state:ledger.get((job['job'],state),0) for state in ('settled','reserved','unknown')}
        if row['reward'] is None:
            continue
        live,=(TARGET/'jobs'/job['job']).glob('*/agent/live')
        trial=live.parent.parent
        result=job.get('result') or {}
        row['solver_exit']=result.get('solver_exit')
        row['timed_out']=result.get('timed_out')
        row['budget_exhausted']=result.get('budget_exhausted')
        u=read(live/'shared-state.json')
        row['token_breakdown']={k:u[k] for k in ('inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens')}
        row['agent_stop']=u.get('stopped')
        events=[json.loads(line) for f in (live/'kz').glob('*.jsonl') for line in f.open(errors='replace') if line.strip()]
        requests=[e for line in (live/'shared.jsonl').read_text().splitlines()
                  if (e:=json.loads(line)).get('event')=='request']
        submit=next((e['time'] for e in events if e['event']=='completion_intent'),None)
        before=sum(not submit or e['time']<submit for e in requests)
        row['first_completion_intent']=submit
        row['requests_before_first_intent']=before
        row['requests_after_first_intent']=len(requests)-before
        row['intent_count']=sum(e['event']=='completion_intent' for e in events)
        stdout=trial/'verifier/test-stdout.txt'
        output=stdout.read_text(errors='replace') if stdout.exists() else ''
        row['official_tests']=[line for line in output.splitlines() if line.startswith(('FAILED ','PASSED ','ERROR '))]
        row['official_assertions']=[line[:350] for line in output.splitlines() if line.startswith(('E   ', 'FAILED '))][:8]
        row['official_result_sha256']=pilot.file_hash(trial/'result.json')
        row['usage_sha256']=pilot.file_hash(live/'shared-state.json')
    return report


def ssh(mode,payload, capture=False):
    here=Path(__file__).resolve().parent
    components=[('pilot','tb2-pilot.py'),('eight','tb2-critic8.py')]
    script='import types\n'
    for name,filename in components:
        script+=f"{name}=types.ModuleType({name!r})\n"
        if name=='eight':
            script+='eight.pilot=pilot\n'
        script+=f"exec({(here/filename).read_text(encoding='utf8')!r},{name}.__dict__)\n"
    if PAIRED_EIGHT:
        script+=f"PAIRED_CONFIG={(TASKS,selection_id)!r}\n"
        if ROUND_EIGHT:
            script+=f"ROUND_TREE_PIN={ACTIVE_TREE!r}\n"
    script+=Path(__file__).read_text(encoding='utf8')
    blob=base64.b64encode(zlib.compress(script.encode())).decode()
    campaign_flag = (TRACE_FLAG if TRACE25 else '--paired-repair-recorded' if RECORDED else '--image-grounding-retest' if IMAGE_RETEST else '--iteration-paired-ten-quota-retry' if HELDOUT_QUOTA_RETRY else '--iteration-paired-ten' if HELDOUT_TEN else '--iteration-paired-eight' if ITERATION_EIGHT else '--selective-paired-eight' if PAIRED_EIGHT else '--selective-eight' if SELECTIVE_EIGHT else '--frozen-eight' if FROZEN_EIGHT else '--recovery-eight' if RECOVERY_EIGHT else '--repaired-eight' if REPAIRED else '--extra-five' if FIVE else '--scheme-json' if SCHEME_JSON else
                     '--retry-quota' if QUOTA_RETRY else '--expand' if EXPAND else '--extra' if EXTRA else '--review' if REVIEW else '')
    # Supply program and payload on stdin for larger selections; Windows limits
    # the size of the command line passed to ssh.exe.
    command="python3 -c \"import base64,sys,zlib;exec(zlib.decompress(base64.b64decode(sys.stdin.buffer.readline())))\" --remote-"+mode+' '+campaign_flag
    ssh_args=['ssh','-T','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12','-i',
              str(Path.home()/'.ssh/cubestudio_notebook'),'lizh639@172.16.108.236',command]
    process=subprocess.run(ssh_args,input=blob+'\n'+json.dumps(payload),text=True,timeout=900,capture_output=capture)
    if process.returncode:
        detail=(process.stderr or '').strip()[-1200:]
        raise RuntimeError(f'Campaign {mode} failed ({process.returncode}): {detail}')
    return process


def main():
    if TRACE25:
        sys.argv.remove(TRACE_FLAG)
    elif RECORDED:
        sys.argv.remove('--paired-repair-recorded')
    elif IMAGE_RETEST:
        sys.argv.remove('--image-grounding-retest')
    elif HELDOUT_QUOTA_RETRY:
        sys.argv.remove('--iteration-paired-ten-quota-retry')
    elif HELDOUT_TEN:
        sys.argv.remove('--iteration-paired-ten')
    elif ITERATION_EIGHT:
        sys.argv.remove('--iteration-paired-eight')
    elif PAIRED_EIGHT:
        sys.argv.remove('--selective-paired-eight')
    elif SELECTIVE_EIGHT:
        sys.argv.remove('--selective-eight')
    elif FROZEN_EIGHT:
        sys.argv.remove('--frozen-eight')
    elif RECOVERY_EIGHT:
        sys.argv.remove('--recovery-eight')
    elif REPAIRED:
        sys.argv.remove('--repaired-eight')
    elif FIVE:
        sys.argv.remove('--extra-five')
    elif SCHEME_JSON:
        sys.argv.remove('--scheme-json')
    elif QUOTA_RETRY:
        sys.argv.remove('--retry-quota')
    elif EXPAND:
        sys.argv.remove('--expand')
    elif EXTRA:
        sys.argv.remove('--extra')
    elif REVIEW:
        sys.argv.remove('--review')
    pilot.ROOT=TARGET
    pilot.prepare=prepare
    if len(sys.argv)==2 and sys.argv[1] in ('--remote-prepare','--remote-launch'):
        if REVIEW and not EXTRA and sys.argv[1]=='--remote-launch':
            first=read(FIRST_BATCH/'health.json')
            check(first['state']=='finished', 'First batch still active; combined remaining spend is not final')
            spending=first['spending']
            # Remaining is the original ledger balance after settled, reserved and uncertain charges.
            check(spending['limit_microcny']==80_000_000 and spending['remaining_microcny']>=BUDGET*1_000_000,
                  'Combined 80 CNY envelope cannot fund the second batch')
            save(TARGET/'combined-budget-admission.json',dict(first_batch_spending=spending,
                 admitted_microcny=BUDGET*1_000_000, combined_limit_microcny=80_000_000))
        mode=sys.argv[1].removeprefix('--remote-')
        if PAIRED_EIGHT and mode=='launch':
            verify_paired(TARGET)
            if HELDOUT_QUOTA_RETRY:
                verify_heldout_quota_retry()
            if NEXT_QUOTA_RETRY:
                verify_next_quota_retry()
        pilot.remote(mode)
        if PAIRED_EIGHT and mode=='prepare':
            verify_paired(TARGET)
        return
    if sys.argv[1:] in (['--remote-status'],['--remote-evidence']):
        print(json.dumps(terminal_evidence() if sys.argv[1]=='--remote-evidence' else status()))
        return
    if sys.argv[1:] in (['--status'],['--evidence']):
        mode=sys.argv[1][2:]
        report=json.loads(ssh(mode,{},capture=True).stdout)
        name='tb2-'+('image-retest-'+ACTIVE_TREE[:12] if IMAGE_RETEST else paired_variant+f'-paired{len(TASKS)}-'+ACTIVE_TREE[:12]+'-'+selection_id if ITERATION_EIGHT else 'selective-paired8-'+selection_id if PAIRED_EIGHT else 'selective8' if SELECTIVE_EIGHT else 'frozen-control8' if FROZEN_EIGHT else 'review-recovery8' if RECOVERY_EIGHT else 'review-repaired8' if REPAIRED else 'review-extra5' if FIVE else 'review-scheme-json' if SCHEME_JSON else
                    'review-quota-retry4' if QUOTA_RETRY else 'review-expand8' if EXPAND else 'review-extra4' if EXTRA else
                    'review' if REVIEW else 'revision')+'-diagnostic-'+mode+'.json'
        if HELDOUT_QUOTA_RETRY:
            name=name.replace('-diagnostic-', '-quota-retry1-diagnostic-')
        if RECORDED:
            name=TARGET.name+'-'+mode+'.json'
        save(Path(__file__).with_name(name),report)
        print(json.dumps(report))
        return
    if sys.argv[1:]==['--remote-smoke']:
        check(socket.gethostname()=='BC-Server01','Wrong preflight host')
        with tempfile.TemporaryDirectory(dir=TARGET.parent, prefix='.tb2-diagnostic-build-') as tmp:
            pilot.ROOT=Path(tmp)/'assembled'
            prepare(json.load(sys.stdin))
            subprocess.run([str(pilot.ROOT/'venv/bin/python'),str(pilot.ROOT/'campaign.py')],cwd=pilot.ROOT,check=True)
        print(f'Temporary {SIZE}-trial package verified, no official runs or model calls.')
        return
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--changes', nargs='*', required=not ITERATION_EIGHT)
    parser.add_argument('--smoke',action='store_true')
    parser.add_argument('--prepare',action='store_true')
    parser.add_argument('--start',action='store_true')
    args=parser.parse_args()
    if ITERATION_EIGHT and args.changes is None:
        release_dir=ITERATION_DIR
        release=read(Path(__file__).resolve().parents[2]/release_dir/'verification/source-lock.json')
        args.changes=release['changes_from_v7']
    data=local_data(args.changes)
    print(json.dumps(dict(trials=TRIALS,campaign_max_cny=BUDGET,prior_batches_combined_max_cny=(None if EXTRA else 80),changed=args.changes,modules=data['arms'][PRIMARY_ARM]['modules'])),flush=True)
    if args.smoke:
        ssh('smoke',data)
    if args.prepare or args.start:
        ssh('prepare',data)
    if args.start:
        key=(Path(__file__).resolve().parents[2]/'.runtime-secrets/taotoken-evolution-20261123.key').read_text().strip()
        check(key,'Missing credential')
        ssh('launch',dict(key=key,hashes=data['hashes']))


if __name__=='__main__':
    main()
