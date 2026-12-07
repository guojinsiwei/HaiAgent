"""One-shot, source-preserving MiniWoB graph review in isolated registries.

No GUI, score writes, online registry writes, or automatic publication. Paid calls
use the original cumulative ablation ledger and each arm's existing model.
"""
from pathlib import Path
from contextlib import closing
import argparse
import copy
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time

ARMS = ('full', 'without_local', 'without_task', 'without_collaboration')
AUDITED = {'full': (27,), 'without_local': (85,), 'without_task': (33, 92)}


def read(path):
    return json.loads(Path(path).read_bytes())


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = encoded(value)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_bytes(raw)
    temporary.replace(path)


def cli(runtime, node, *args):
    return json.loads(subprocess.check_output([node, str(runtime / 'cli.mjs'), *args],
        text=True, encoding='utf-8', timeout=120))


def check_stop(root, output):
    for directory in (root, output):
        for name in ('USER-STOP.json', 'STOP-REQUEST.json'):
            if (directory / name).exists():
                raise RuntimeError('user stop present: ' + str(directory / name))


def accounting(config):
    path = Path(config['path']).resolve()
    if not path.is_file() or config['bucket'] != 'ablation':
        raise ValueError('existing ablation ledger required')
    if config['total_limit_cny'] != 1000 or config['bucket_limit_cny'] != 1000:
        raise ValueError('explicit existing cumulative 1000 CNY authorization required')
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        limits = dict(db.execute('SELECT name,amount FROM limits'))
        if limits.get('total') != 1000 or limits.get('bucket:ablation') != 1000:
            raise ValueError('ledger ceiling differs; review never changes limits')
        return db.execute('SELECT status,COUNT(*),SUM(charge) FROM calls GROUP BY status').fetchall()


def copy_registry(source, target, runtime_sha):
    """Freeze one atomically-written state and only the artifacts it references."""
    raw = (source / 'experience-store.json').read_bytes()
    state = json.loads(raw)
    target.mkdir(parents=True, exist_ok=False)
    (target.parent / 'original-experience-store.json').write_bytes(raw)
    references = {row['path']: sha for sha, row in state['sources'].items()}
    for record in state.get('proposals', {}).values():
        analysis = record['proposal']['analysis']
        for kind in ('request', 'response'):
            if kind + '_path' in analysis:
                references[analysis[kind + '_path']] = analysis[kind + '_sha256']
    for relative, expected in references.items():
        relative = Path(relative)
        if relative.is_absolute() or '..' in relative.parts:
            raise ValueError('registry artifact must be a confined relative path')
        content = (source / relative).read_bytes()
        if digest(content) != expected:
            raise ValueError('registry artifact hash mismatch')
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
    old_sha = state['runtime_sha256']
    state['runtime_sha256'] = runtime_sha
    save(target / 'experience-store.json', state)
    return {'original_registry_sha256': digest(raw), 'old_runtime_sha256': old_sha,
            'runtime_sha256': runtime_sha, 'active': state['active'],
            'copied_artifacts': len(references), 'mutation': 'isolated copy runtime pin only'}


def evidence_score(snapshot):
    monitor = [f for f in snapshot.get('feedback', []) if f.get('role') == 'monitor']
    ineffective = sum((f.get('latest_action') or {}).get('outcome') == 'ineffective' for f in monitor)
    stalled = sum(f.get('verdict') in ('stalled', 'regression') for f in monitor)
    uncertain = sum((f.get('latest_action') or {}).get('outcome') == 'uncertain' for f in monitor)
    return ineffective * 3 + stalled * 2, {'ineffective': ineffective,
                                          'stalled': stalled, 'uncertain': uncertain}


def freeze_scored(root, arm, manifest, current, target):
    training = {task['id']: task for task in manifest['tasks'] if task['split'] == 'train'}
    scored = read(root / 'arms' / arm / 'status.json')['results']
    rows = []
    seen = set()
    target.mkdir(parents=True, exist_ok=True)
    for result in sorted(scored, key=lambda r: r['index']):
        index = result['index']
        if index in seen:
            raise ValueError('duplicate scored episode index')
        seen.add(index)
        source = root / 'arms' / arm / 'episodes' / f'{index:03d}' / 'batch-source.json'
        raw = source.read_bytes()
        snapshot = json.loads(raw)
        task = training.get(snapshot['taskId'])
        if task is None:
            raise ValueError('scored history is not a declared training task')
        if not snapshot.get('halted') or not any(e.get('type') == 'halt' and
                e.get('reason') == snapshot['halted'] for e in snapshot.get('events', [])):
            raise ValueError('scored trajectory is not sealed')
        frozen = target / f'{index:03d}.json'
        frozen.write_bytes(raw)
        score, facts = evidence_score(snapshot)
        rows.append({'index': index, 'task_id': snapshot['taskId'], 'domain': task['domain'],
            'sha256': digest(raw), 'path': str(frozen.resolve()), 'original_path': str(source.resolve()),
            'same_parent': snapshot.get('collaborationEvolution') == current,
            'official_score': result.get('official_score'), 'evidence_score': score,
            'monitor_counts': facts})
    return rows


def choose_sources(rows, arm, count=8):
    eligible = [r for r in rows if r['same_parent']]
    if len(eligible) < count:
        raise ValueError(f'{arm}: insufficient scored trajectories for the current parent')
    chosen = []
    def add(row, reason):
        if row not in [x[0] for x in chosen] and len(chosen) < count:
            chosen.append((row, reason))
    for index in AUDITED.get(arm, ()):
        match = next((r for r in eligible if r['index'] == index), None)
        if match:
            add(match, 'previously audited coordination example; unchanged original evidence')
    ranked = sorted(eligible, key=lambda r: (r['evidence_score'], r['index']), reverse=True)
    for domain in sorted({r['domain'] for r in eligible}):
        add(next(r for r in ranked if r['domain'] == domain), 'application-domain coverage')
    controls = sorted((r for r in eligible if r.get('official_score') == 1),
                      key=lambda r: (-r['monitor_counts']['uncertain'], r['evidence_score'], -r['index']))
    for row in controls[:2]:
        add(row, 'successful training counterexample')
    for row in ranked:
        add(row, 'observed semantic nonprogress; most recent breaks ties')
    if len(chosen) != count:
        raise ValueError('selection did not produce a complete review batch')
    return [dict(row, selection_reason=reason) for row, reason in chosen]


def prepare_arm(runtime, source_root, out, arm, node):
    work = out / arm
    prepared = work / 'prepared.json'
    if prepared.exists():
        return read(prepared)
    if work.exists():
        raise ValueError('partial preparation exists; inspect before reusing: ' + str(work))
    work.mkdir(parents=True)
    plan = read(source_root / 'plan.json')
    shared = dict(plan['shared_budget'], total_limit_cny=1000, bucket_limit_cny=1000)
    budget = accounting(shared)
    lock = cli(runtime, node, 'lock')['sha256']
    migration = copy_registry(source_root / 'arms' / arm / 'registry', work / 'registry', lock)
    current = cli(runtime, node, 'runtime-config', '--registry', str(work / 'registry'), '--mode', 'enforce')
    manifest_file = source_root / plan.get('execution_manifest', 'manifest-300.json')
    if not manifest_file.exists():
        manifest_file = source_root / 'manifest.json'
    manifest = read(manifest_file)
    all_rows = freeze_scored(source_root, arm, manifest, current['config'], work / 'sources')
    selected = choose_sources(all_rows, arm)
    selected_hashes = {r['sha256'] for r in selected}
    history = [r['path'] for r in all_rows if r['sha256'] not in selected_hashes]
    domains = {r['domain'] for r in selected}
    manifest = copy.deepcopy(manifest)
    manifest['evolution_plan'].update(min_distinct_training_tasks=8,
        min_domains=min(manifest['evolution_plan']['min_domains'], len(domains)))
    save(work / 'manifest.json', manifest)
    save(work / 'selection.json', {'selected': selected, 'history': all_rows,
        'history_search_enabled': arm != 'without_collaboration',
        'selection_scope': 'scored training only, same active parent for the eight direct inputs'})
    cfg = read(source_root / 'base-config.json')
    for key in ('api_key', 'provider_key_file', 'context_evolution', 'harness_evolution', 'collaboration_registry'):
        cfg.pop(key, None)
    cfg.update(task_id=arm + '-graph-review', batch_registry=str((work / 'registry').resolve()),
        allow_live=True, monetary_limits_disabled=False, budget_cny=2, max_requests=2,
        max_seconds=600, transport_recoveries=0, bounded_response_recovery=False,
        role_reasoning_effort='low', solver_reasoning_effort='low', output_recovery_reasoning_effort='low',
        task_memory_enabled=arm != 'without_local', collaboration_evolution=current['config'],
        collaboration_source_sha256=lock, collaboration_learning={'enabled': False},
        online_ablation_arm=arm, shared_budget=shared,
        transport_gate_directory=str(source_root / 'control' / 'transport'),
        provider_hold_file=str(source_root / 'provider-hold.json'))
    save(work / 'run-config.json', cfg)
    report = {'arm': arm, 'runtime': str(runtime), 'runtime_sha256': lock,
        'source_root': str(source_root), 'node': node, 'source_files': [r['path'] for r in selected],
        'history_files': history, 'migration': migration, 'parent': current,
        'budget_before': budget, 'model': cfg['role_model'], 'reasoning_effort': 'low',
        'max_actual_requests': 2, 'max_cny': 2, 'gui_actions': 0, 'publication_authorized': False}
    save(prepared, report)
    return report


def graph_diff(before, after):
    old = {n['id']: n for n in before.get('nodes', [])}
    new = {n['id']: n for n in after.get('nodes', [])}
    return {'changed': before != after, 'added': sorted(new.keys() - old.keys()),
        'removed': sorted(old.keys() - new.keys()),
        'modified': sorted(k for k in old.keys() & new.keys() if old[k] != new[k]),
        'top_level_changed': sorted(k for k in set(before) | set(after)
                                    if k != 'nodes' and before.get(k) != after.get(k))}


def run_arm(runtime, out, arm):
    from python.batch_learning import learn_batch
    from python.runtime import MeteredClient
    work = out / arm
    prepared = read(work / 'prepared.json')
    final = work / 'summary.json'
    if final.exists():
        return read(final)
    marker = work / 'request-started.json'
    if marker.exists() or (work / 'learning').exists():
        raise RuntimeError('prior attempt may have billed; inspect it, never automatically replay')
    cfg = read(work / 'run-config.json')
    accounting(cfg['shared_budget'])
    check_stop(Path(prepared['source_root']), out)
    if cli(runtime, prepared['node'], 'lock')['sha256'] != prepared['runtime_sha256']:
        raise ValueError('review runtime changed after preparation')
    for row in read(work / 'selection.json')['history']:
        if digest(Path(row['path']).read_bytes()) != row['sha256']:
            raise ValueError('frozen review input changed')
    # Exclusive write is the durable one-shot barrier, before any client request.
    with marker.open('x', encoding='utf-8') as stream:
        json.dump({'at': time.time(), 'max_requests': 2, 'max_cny': 2}, stream)
    meter = None
    result = {'arm': arm, 'published': False, 'gui_actions': 0, 'model': cfg['role_model']}
    try:
        meter = MeteredClient(cfg, work / 'learning-meter')
        result['learning'] = learn_batch(cfg, read(work / 'manifest.json'), prepared['source_files'],
            work / 'learning', meter, prepared['node'], prepared['history_files'])
    except Exception as error:
        result['error_type'] = type(error).__name__
        result['error'] = (getattr(error, 'stderr', None) or str(error))[-6000:]
        if (work / 'learning' / 'status.json').exists():
            result['learning'] = read(work / 'learning' / 'status.json')
    finally:
        if meter is not None:
            result.update(actual_requests=len(meter.calls), reserved_or_spent_cny=meter.spent,
                accounting=[{k: r[k] for k in ('id', 'status', 'charge_cny', 'shared_id') if k in r}
                            for r in meter.calls.values()])
            if meter.shared:
                meter.shared.close()
        candidate = result.get('learning', {}).get('candidate')
        if candidate:
            result['graph_diff'] = graph_diff(prepared['parent']['config'].get('workflow', {}),
                                              candidate.get('workflow', {}))
            result['candidate_id'] = candidate['id']
        result['decisions'] = [read(p) for p in sorted((work / 'learning').glob('workflow-decision-*.json'))]
        result['budget_after'] = accounting(cfg['shared_budget'])
        save(final, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, required=True)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--control-root', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--node', required=True)
    parser.add_argument('--arms', nargs='+', choices=ARMS, default=list(ARMS))
    parser.add_argument('--prepare-only', action='store_true')
    args = parser.parse_args()
    args.runtime = args.runtime.resolve()
    args.out = args.out.resolve()
    if len(set(args.arms)) != len(args.arms):
        raise ValueError('duplicate arm would duplicate the paid review')
    if any(args.out == r.resolve() or args.out in r.resolve().parents or r.resolve() in args.out.parents
           for r in (args.root, args.control_root)):
        raise ValueError('review must have its own output directory')
    args.out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(args.runtime / 'yz_source'))
    results = []
    for arm in args.arms:
        source = (args.control_root if arm == 'without_collaboration' else args.root).resolve()
        check_stop(source, args.out)
        try:
            prepared = prepare_arm(args.runtime, source, args.out, arm, args.node)
            result = prepared if args.prepare_only else run_arm(args.runtime, args.out, arm)
        except Exception as error:
            result = {'arm': arm, 'status': 'blocked', 'error': str(error)[-2000:]}
        results.append(result)
        save(args.out / ('preflight.json' if args.prepare_only else 'summary.json'),
             {'arms': results, 'total_probe_ceiling_cny': 8,
              'shared_cumulative_ceiling_cny': 1000, 'publication': False, 'gui_actions': 0})
        print(json.dumps({k: v for k, v in result.items() if k in
            ('arm', 'status', 'error', 'candidate_id', 'graph_diff', 'actual_requests', 'reserved_or_spent_cny')},
            ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
