"""Zero-API SUZ 0.3 runtime preflight for campaign hosts and Linux containers.

CLI: python runtime_preflight.py --suz-root /campaign/SUZ \
     --source-lock /campaign/source-lock.json --output /results/runtime-preflight
Harness: verify_runtime(out, suz_root=..., source_lock=...)

The default roots can be overridden by SUZ_ROOT and SUZ_SOURCE_LOCK. This imports
the release's real Python runtime and drives its real Node RPC with scripted model
answers and a synthetic desktop. It does not launch a desktop or contact an API.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from datetime import datetime, timezone
import hashlib
import importlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import socket
import subprocess
import sys
import traceback
from unittest.mock import patch


EXPECTED_NAME = 'suz-semantic-five-role'
EXPECTED_VERSION = '0.3.0'
ROLES = {'converter', 'planner', 'solver', 'monitor', 'critic'}
REQUIRED_FILES = {
    'package.json', 'config/example.json',
    'python/suz_agent.py', 'python/runtime.py', 'python/upstream.py',
    'python/actions.py', 'python/compat.py', 'python/visual.py',
    'python/local_scenarios.py', 'python/offline_demo.py',
    'src/controller.mjs', 'src/rpc.mjs', 'src/prompts.mjs',
    'src/semantic-trace.mjs', 'src/visual-evidence.mjs', 'src/visual-warnings.mjs',
    'src/snapshot-file.mjs', 'vendor/opencua/opencua_agent.py',
    'frozen-hld-v8/src/semantic-planner.mjs', 'frozen-hld-v8/src/memory.mjs',
}


def _require(condition, message):
    if not condition:
        raise RuntimeError(message)


def _sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _inside(path, root):
    return path == root or root in path.parents


def _locked_sources(root, lock_path):
    lock = json.loads(lock_path.read_text(encoding='utf-8-sig'))
    files = lock.get('files')
    _require(isinstance(files, dict) and files, 'source-lock.files must map SUZ-relative paths to SHA256 strings')
    _require(REQUIRED_FILES <= set(files), 'release lock lacks required runtime files: ' + ', '.join(sorted(REQUIRED_FILES - set(files))))
    verified = {}
    for name, expected in sorted(files.items()):
        _require(isinstance(name, str) and '\\' not in name, 'release lock paths must use forward slashes')
        relative = PurePosixPath(name)
        _require(not relative.is_absolute() and '..' not in relative.parts and ':' not in name,
                 'release lock path must stay within SUZ_ROOT: ' + name)
        _require(isinstance(expected, str) and re.fullmatch(r'[0-9a-fA-F]{64}', expected),
                 'invalid SHA256 for ' + name)
        target = (root / Path(*relative.parts)).resolve()
        _require(_inside(target, root) and target.is_file(), 'missing or escaped release file: ' + name)
        actual = _sha256(target)
        _require(actual == expected.lower(), 'release source hash mismatch: ' + name)
        verified[name] = actual
    return verified


def _check_cached_imports(root):
    # Never silently reuse an older SUZ loaded by the caller before this preflight.
    for name, module in list(sys.modules.items()):
        if not (name == 'python' or name.startswith('python.') or name.startswith('_suz_pinned_opencua')):
            continue
        filename = getattr(module, '__file__', None)
        paths = [Path(filename).resolve()] if filename else [Path(p).resolve() for p in getattr(module, '__path__', [])]
        _require(paths and all(_inside(path, root) for path in paths),
                 'conflicting cached runtime import: ' + name + ' (start a fresh process using this release)')


def _import_runtime(root):
    _check_cached_imports(root)
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    importlib.invalidate_caches()
    names = ('python.runtime', 'python.suz_agent', 'python.local_scenarios', 'python.offline_demo')
    modules = {name: importlib.import_module(name) for name in names}
    origins = {}
    for name, module in modules.items():
        origin = Path(module.__file__).resolve()
        _require(_inside(origin, root), 'loaded runtime outside requested release: ' + name)
        origins[name] = str(origin)
    runtime = modules['python.runtime']
    _require(Path(runtime.ROOT).resolve() == root, 'ControllerBridge.ROOT does not match SUZ_ROOT')
    official = modules['python.suz_agent'].Official
    official_origin = Path(official.__file__).resolve()
    _require(official_origin == (root / 'vendor/opencua/opencua_agent.py').resolve(),
             'pinned Solver came from another release')
    origins['pinned_solver'] = str(official_origin)
    origins['controller_rpc'] = str(root / 'src/rpc.mjs')
    _check_cached_imports(root)
    return modules, origins


def _jsonlines(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def _check_run(directory, *, require_audit):
    state = json.loads((directory / 'controller.json').read_text(encoding='utf-8'))
    ledger = {}
    for row in _jsonlines(directory / 'cost-ledger.jsonl'):
        ledger[row['id']] = row
    counts = Counter(row['role'] for row in ledger.values())
    _require(set(counts) == ROLES and all(counts[role] > 0 for role in ROLES),
             'incomplete five-role request coverage in ' + directory.name)
    _require(all(row['status'] == 'settled' for row in ledger.values()),
             'unsettled scripted request in ' + directory.name)
    applied = Counter(event['role'] for event in state['events'] if event['type'] == 'role_applied')
    _require(all(applied[role] > 0 for role in ROLES - {'solver'}),
             'a reasoning role never successfully applied its result in ' + directory.name)
    _require(state['halted'] == 'visually_accepted' and state['review']['accepted'] is True,
             'mock closure was not accepted by Critic in ' + directory.name)
    _require(state['planner']['switches'] >= 1 and state['memoryEffects'],
             'mock did not exercise stagnation/replanning/memory binding in ' + directory.name)
    _require(state['semanticTrace']['records'] and state['semanticTrace']['current'],
             'Converter did not create a semantic trace in ' + directory.name)
    _require(not state['roleErrors'], 'role protocol error in successful runtime preflight: ' + directory.name)
    critic_stages = Counter(event['stage'] for event in state['events']
                            if event['type'] == 'role_applied' and event['role'] == 'critic')
    _require(critic_stages['plan'] > 0 and critic_stages['review'] > 0, 'Critic plan/review missing')
    if require_audit:
        _require(critic_stages['audit'] > 0 and state['completionAudit']['decision'] == 'supported',
                 'independent completion audit missing')
    agent_events = _jsonlines(directory / 'agent.jsonl')
    _require(any(event['event'] == 'prediction' and event.get('actions') == ['DONE'] for event in agent_events),
             'pinned Solver did not reach final DONE in ' + directory.name)
    _require(any(event['type'] == 'action_dispatched' for event in state['events']), 'no GUI action was dispatched')
    return {
        'directory': str(directory), 'role_request_counts': dict(sorted(counts.items())),
        'successful_role_applications': dict(sorted(applied.items())),
        'solver_predictions': sum(event['event'] == 'prediction' for event in agent_events),
        'critic_stages': dict(sorted(critic_stages.items())), 'route_switches': state['planner']['switches'],
        'memory_route_bindings': len(state['memoryEffects']),
        'semantic_records': len(state['semanticTrace']['records']),
        'final_status': state['halted'], 'final_action': 'DONE',
        'scripted_ledger_charge_cny': sum(row['charge_cny'] for row in ledger.values()),
        'live_model_calls': 0, 'real_spend_cny': 0,
    }


def verify_runtime(out, *, suz_root=None, source_lock=None):
    """Fail closed on old/mixed source or an incomplete five-role mock execution.

    out must be a new or empty directory. Returns a JSON-serializable evidence
    dictionary and writes runtime-preflight.json plus complete per-run artifacts.
    Any failure raises RuntimeError; it never enables live inference.
    """
    root = Path(suz_root or os.environ.get('SUZ_ROOT', '/campaign/SUZ')).resolve()
    lock_path = Path(source_lock or os.environ.get('SUZ_SOURCE_LOCK', '/campaign/source-lock.json')).resolve()
    output = Path(out).resolve()
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise FileExistsError('preflight output must be a fresh or empty directory: ' + str(output))
    output.mkdir(parents=True, exist_ok=True)
    report_path = output / 'runtime-preflight.json'
    attempts = {'live_transport': 0, 'urlopen': 0, 'socket_connect': 0}
    evidence = {
        'schema_version': 1, 'status': 'running', 'passed': False,
        'created_at_utc': datetime.now(timezone.utc).isoformat(),
        'scope': 'scripted five-role RPC and synthetic-desktop integration; not real-model or benchmark performance',
        'suz_root': str(root), 'source_lock': str(lock_path), 'output': str(output),
        'python_executable': sys.executable, 'python_version': platform.python_version(),
        'platform': platform.platform(), 'live_model_calls': 0, 'real_spend_cny': 0,
        'blocked_network_attempts': attempts,
    }

    def forbidden(kind):
        def block(*args, **kwargs):
            attempts[kind] += 1
            raise AssertionError('runtime preflight forbids ' + kind)
        return block

    try:
        hashes = _locked_sources(root, lock_path)
        evidence['release_lock_sha256'] = _sha256(lock_path)
        evidence['verified_file_count'] = len(hashes)
        evidence['verified_files'] = hashes
        package = json.loads((root / 'package.json').read_text(encoding='utf-8-sig'))
        _require(package.get('name') == EXPECTED_NAME and package.get('version') == EXPECTED_VERSION,
                 'expected ' + EXPECTED_NAME + ' ' + EXPECTED_VERSION + ', got ' + str(package))
        evidence['package'] = {'name': package['name'], 'version': package['version']}
        config = json.loads((root / 'config/example.json').read_text(encoding='utf-8-sig'))
        _require(config.get('allow_live') is False and not config.get('shared_budget'),
                 'mock example config must disable live calls and real shared-budget accounting')
        node = shutil.which('node')
        _require(node is not None, 'Node.js is required for the real five-role RPC')
        node_version = subprocess.run([node, '--version'], check=True, capture_output=True, text=True, timeout=10).stdout.strip()
        _require(re.fullmatch(r'v\d+\.\d+\.\d+', node_version) and int(node_version[1:].split('.')[0]) >= 22,
                 'Node.js >=22 is required, got ' + node_version)
        evidence['node'] = {'executable': node, 'version': node_version}
        with ExitStack() as guards:
            guards.enter_context(patch('urllib.request.urlopen', side_effect=forbidden('urlopen')))
            guards.enter_context(patch.object(socket.socket, 'connect', side_effect=forbidden('socket_connect')))
            guards.enter_context(patch.object(socket.socket, 'connect_ex', side_effect=forbidden('socket_connect')))
            modules, origins = _import_runtime(root)
            evidence['loaded_sources'] = origins
            guards.enter_context(patch.object(modules['python.runtime'].MeteredClient, '_send', side_effect=forbidden('live_transport')))
            with (output / 'mock-runtime.log').open('w', encoding='utf-8') as log, redirect_stdout(log), redirect_stderr(log):
                demo = modules['python.offline_demo'].run(output / 'offline-demo')
                closed_loop = modules['python.local_scenarios'].run_case(
                    output / 'stagnation-closed-loop', 'stagnation_then_replan', {}, {}, True)
            _require(demo['final_actions'] == ['DONE'] and demo['live_model_calls'] == 0, 'offline demo failed')
            _require(closed_loop['passed'] and closed_loop['fixture_saved'] and closed_loop['live_model_calls'] == 0,
                     'synthetic desktop closed loop failed')
            evidence['checks'] = [
                _check_run(output / 'offline-demo', require_audit=False),
                _check_run(output / 'stagnation-closed-loop', require_audit=True),
            ]
        _require(not any(attempts.values()), 'a forbidden network or inference path was attempted')
        _require(_locked_sources(root, lock_path) == hashes, 'source changed during runtime preflight')
        evidence['status'] = 'passed'
        evidence['passed'] = True
        evidence['scripted_model_calls'] = sum(sum(run['role_request_counts'].values()) for run in evidence['checks'])
        evidence['finished_at_utc'] = datetime.now(timezone.utc).isoformat()
        report_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        return evidence
    except BaseException as error:
        evidence['status'] = 'failed'
        evidence['error'] = {'type': type(error).__name__, 'message': str(error)}
        evidence['finished_at_utc'] = datetime.now(timezone.utc).isoformat()
        report_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        (output / 'failure.txt').write_text(traceback.format_exc(), encoding='utf-8')
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            raise
        raise RuntimeError('SUZ runtime preflight failed; see ' + str(report_path) + ': ' + str(error)) from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suz-root', help='SUZ 0.3 release root (default SUZ_ROOT or /campaign/SUZ)')
    parser.add_argument('--source-lock', help='release files hash lock (default SUZ_SOURCE_LOCK or /campaign/source-lock.json)')
    parser.add_argument('--output', required=True, help='new or empty evidence directory')
    args = parser.parse_args()
    try:
        result = verify_runtime(args.output, suz_root=args.suz_root, source_lock=args.source_lock)
    except (RuntimeError, FileExistsError) as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps({key: result[key] for key in ('status', 'package', 'suz_root', 'verified_file_count',
                     'scripted_model_calls', 'live_model_calls', 'real_spend_cny', 'output')}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
