"""CLI deliberately supports offline development only until live safeguards are implemented."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

from adapters.adas_gui.freeze import freeze_candidate, load_frozen, sha256
from adapters.adas_gui.offline import FixtureTransport
from common.budget import Budget
from common.evaluator import EpisodeEvaluator, select_candidate, write_json
from common.model_client import ModelClient

PROJECT = Path(__file__).resolve().parents[2]


def validate_config(config):
    if config.get('mode') != 'offline':
        raise ValueError('live execution is unavailable: verified OS sandbox, real GUI broker, model snapshot and frozen experiment protocol are required')
    for key in ('episodes', 'model_requests', 'tokens', 'cost_usd'):
        value = config.get('budget', {}).get(key)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value < 0:
            raise ValueError(f'Missing or invalid global budget: {key}')
    if config.get('model', {}).get('model_id') != 'synthetic-fixture-v1':
        raise ValueError('Offline mode requires synthetic-fixture-v1')
    search = config.get('search', {})
    if type(search.get('new_candidates', 1)) is not int or not 0 <= search.get('new_candidates', 1) <= 20:
        raise ValueError('new_candidates must be 0..20')
    if type(search.get('debug_max', 3)) is not int or not 0 <= search.get('debug_max', 3) <= 3:
        raise ValueError('debug_max must be 0..3')
    episode = config.get('episode', {})
    for key, default in [('repeats', 1), ('test_repeats', 1), ('max_actions', 50), ('max_model_requests', 150), ('max_observations', 200), ('max_seconds', 30)]:
        value = episode.get(key, default)
        if (not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value <= 0
                or (key != 'max_seconds' and type(value) is not int)):
            raise ValueError(f'Invalid episode limit: {key}')
    minimum = episode.get('min_observe_interval', 0)
    if not isinstance(minimum, (int, float)) or isinstance(minimum, bool) or not math.isfinite(minimum) or minimum < 0:
        raise ValueError('Invalid min_observe_interval')
    top_k = config.get('selection', {}).get('top_k', 3)
    if type(top_k) is not int or not 1 <= top_k <= 3:
        raise ValueError('top_k must be 1..3')


def read_manifest(path):
    tasks = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if not isinstance(tasks, list) or not tasks:
        raise ValueError('Manifest must contain a nonempty task list')
    seen = set()
    for task in tasks:
        if not isinstance(task, dict) or not isinstance(task.get('instruction'), str) or not task['instruction'].strip():
            raise ValueError('Each task needs an instruction')
        task_id = task.get('task_id')
        if not isinstance(task_id, str) or not task_id or task_id in seen:
            raise ValueError('Each task needs a unique nonempty task_id')
        seen.add(task_id)
    return tasks


def load_config(path):
    config = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    validate_config(config)
    return config


def development_manifests(config):
    manifests = {split: read_manifest(PROJECT / config['manifests'][split]) for split in ('opt', 'select')}
    opt = {task['task_id'] for task in manifests['opt']}
    select = {task['task_id'] for task in manifests['select']}
    if opt & select:
        raise ValueError('Optimization and selection task ids overlap')
    return manifests


def verify_upstream():
    lock_path = PROJECT / 'upstream-lock.json'
    if not lock_path.exists():
        raise ValueError('Missing pinned upstream-lock.json')
    lock = json.loads(lock_path.read_text(encoding='utf-8-sig'))
    checkout = PROJECT / lock['checkout_relative_path']
    head = subprocess.run(['git', '-C', str(checkout), 'rev-parse', 'HEAD'],
                          capture_output=True, text=True, check=True).stdout.strip()
    if head != lock['commit']:
        raise ValueError('Upstream commit differs from pinned lock')
    for name, metadata in lock['files'].items():
        path = checkout / name
        if not path.is_file() or sha256(path) != metadata['sha256']:
            raise ValueError(f'Upstream source hash mismatch: {name}')
    return {'lock_sha256': sha256(lock_path), 'commit': head}


def services(config, output):
    budget = Budget(config['budget'])
    model = ModelClient(config=config['model'], transport=FixtureTransport(), ledger=output / 'usage.jsonl', budget=budget)
    return model, budget


def accounting(model, budget, path):
    records = [r for r in model.records if r.get('status') != 'pending']
    phases = {}
    for record in records:
        phase = record.get('phase', 'unknown')
        bucket = phases.setdefault(phase, {'requests': 0, 'actual_tokens': 0, 'cost_usd': 0})
        bucket['requests'] += 1
        bucket['actual_tokens'] += record.get('tokens', 0)
        bucket['cost_usd'] += record.get('cost_usd', 0) or 0
    value = {'synthetic': True, 'phases': phases, 'reserved_budget': budget.snapshot(),
             'note': 'Fixture tokens are synthetic. Reserved tokens are conservative bounds; actual_tokens are ledger usage.'}
    write_json(path, value)
    return value


def optimize(config, dry_run):
    if not dry_run:
        raise ValueError('Offline optimization requires --dry-run; no live execution is implemented')
    from adapters.adas_gui.search import MetaAgentSearch
    verify_upstream()
    manifests = development_manifests(config)
    output = PROJECT / config['output_dir']
    output.mkdir(parents=True, exist_ok=True)
    cfg_path = output / 'run-config.json'
    if cfg_path.exists() and json.loads(cfg_path.read_text(encoding='utf-8')) != config:
        raise ValueError('Run config changed: use a new output directory')
    manifest_path = output / 'run-manifests.json'
    if manifest_path.exists():
        if json.loads(manifest_path.read_text(encoding='utf-8')) != manifests:
            raise ValueError('Development manifest contents changed; use a new output directory')
    elif (output / 'search_state.json').exists():
        raise ValueError('Cannot resume without original development manifest snapshot')
    else:
        write_json(manifest_path, manifests)
    write_json(cfg_path, config)
    model, budget = services(config, output)
    evaluator = EpisodeEvaluator(model, budget, manifests, output, config.get('episode'))
    archive = MetaAgentSearch(model, evaluator, output, config.get('search', {})).optimize()
    digest = hashlib.sha256(json.dumps(archive, sort_keys=True).encode()).hexdigest()
    selection_path = output / 'selection.json'
    checkpoint = output / 'selection-state.json'
    if checkpoint.exists():
        state = json.loads(checkpoint.read_text(encoding='utf-8'))
        if state.get('status') != 'completed' or state.get('archive_sha256') != digest:
            raise ValueError('Selection has unknown effects or archive changed; manual reconciliation required')
        budget.restore(state['budget'])
        selected = json.loads(selection_path.read_text(encoding='utf-8'))['selected']
    else:
        write_json(checkpoint, {'status': 'pending', 'archive_sha256': digest, 'budget': budget.snapshot()})
        choice = select_candidate(archive, evaluator, selection_path, config.get('selection', {}).get('top_k', 3))
        selected = choice['candidate_id']
        write_json(checkpoint, {'status': 'completed', 'archive_sha256': digest, 'budget': budget.snapshot()})
    accounting(model, budget, output / 'cost-summary.json')
    return {'mode': 'offline', 'synthetic': True, 'archive_size': len(archive), 'selected': selected,
            'output_dir': str(output.resolve())}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('check', 'optimize'):
        command = commands.add_parser(name)
        command.add_argument('--config', required=True)
        if name == 'optimize':
            command.add_argument('--dry-run', action='store_true')
    freeze = commands.add_parser('freeze')
    freeze.add_argument('--candidate', required=True)
    freeze.add_argument('--config')
    freeze.add_argument('--output', required=True)
    evaluate = commands.add_parser('evaluate')
    evaluate.add_argument('--frozen', required=True)
    evaluate.add_argument('--manifest', required=True)
    evaluate.add_argument('--output', required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'check':
            config = load_config(args.config)
            provenance = verify_upstream()
            manifests = development_manifests(config)
            result = {'mode': 'offline', 'synthetic': True, 'upstream': provenance,
                      'tasks': {key: len(tasks) for key, tasks in manifests.items()},
                      'live_ready': False, 'candidate_isolation': 'development subprocess; not an OS sandbox'}
        elif args.command == 'optimize':
            result = optimize(load_config(args.config), args.dry_run)
        elif args.command == 'freeze':
            verify_upstream()
            config_path = args.config or Path(args.candidate).parents[1] / 'run-config.json'
            config = load_config(config_path)
            run_dir = Path(args.candidate).parents[1]
            original_config = json.loads((run_dir / 'run-config.json').read_text(encoding='utf-8'))
            original_manifests = json.loads((run_dir / 'run-manifests.json').read_text(encoding='utf-8'))
            if config != original_config or development_manifests(config) != original_manifests:
                raise ValueError('Cannot freeze with changed config or development manifests')
            frozen = freeze_candidate(args.candidate, args.output, config, original_manifests)
            result = {'frozen_dir': str(frozen), 'synthetic': True}
        else:
            frozen = load_frozen(args.frozen)
            config = frozen['config']
            validate_config(config)
            tasks = read_manifest(args.manifest)
            known = {t['task_id'] for tasks_ in frozen['manifests'].values() for t in tasks_}
            if any(t['task_id'] in known for t in tasks):
                raise ValueError('Test task ids overlap frozen development tasks')
            output = Path(args.output)
            if output.exists() and any(output.iterdir()):
                raise ValueError('Test output must be empty to avoid untracked repeated evaluation')
            output.mkdir(parents=True, exist_ok=True)
            write_json(output / 'test-manifest.json', tasks)
            write_json(output / 'test-input.json', {'manifest_sha256': sha256(output / 'test-manifest.json'),
                       'frozen_manifest_sha256': sha256(Path(args.frozen) / 'frozen.json')})
            model, budget = services(config, output)
            evaluator = EpisodeEvaluator(model, budget, {'test': tasks}, output, config.get('episode'))
            rows = evaluator(frozen['code'], frozen['metadata']['candidate_id'], split='test')
            result = {'synthetic': True, 'episodes': len(rows),
                      'mean_score': sum(r['score'] for r in rows) / len(rows), 'evaluations': rows}
            write_json(output / 'evaluation.json', result)
            accounting(model, budget, output / 'cost-summary.json')
        print(json.dumps(result, ensure_ascii=True))
        return 0
    except (ValueError, RuntimeError, OSError, KeyError) as exc:
        print(json.dumps({'error': str(exc), 'type': type(exc).__name__}, ensure_ascii=True), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
