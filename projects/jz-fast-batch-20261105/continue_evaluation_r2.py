"""Finite continuation after r2 exits; reuse completed work and the original budget."""
from pathlib import Path
from contextlib import closing
import argparse
import copy
import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import time
import traceback

R = Path(__file__).resolve().parent
B = Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
REMOTE_ROOT = '/data/share/lizh639/jz-live-validation-20261104/fast-batch-20261105'
NODE = str(B / '.venv/bin/node')


def read(path): return json.loads(Path(path).read_bytes())
def digest(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def save(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
def require(condition, message):
    if not condition: raise ValueError(message)
def cli(*args):
    return json.loads(subprocess.check_output([NODE, str(R / 'runtime-r2/cli.mjs'), *args], text=True))


def alive(pid):
    require(type(pid) is int and pid > 0, 'invalid previous process identity')
    stat = Path('/proc') / str(pid) / 'stat'
    if stat.exists() and stat.read_text().rsplit(')', 1)[-1].strip().split()[0] == 'Z':
        return False
    try: os.kill(pid, 0)
    except ProcessLookupError: return False
    return True


def budget_snapshot(root):
    database = Path(root) / 'budget.sqlite'
    require(database.is_file(), 'original shared budget is missing')
    with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(row) for row in db.execute('select * from calls order by id')]
        limits = dict(db.execute('select name,amount from limits'))
    require(limits.get('total') == 10 and limits.get('bucket:batch') == 10, 'original 10 CNY limits changed')
    require(all(row['status'] in ('reserved', 'settled') and row['charge'] >= 0 for row in rows), 'invalid accounting row')
    total = sum(row['charge'] for row in rows)
    require(total <= 10 + 1e-8, 'original hard budget already exceeded')
    return {'charged_and_reserved_cny': total, 'remaining_cny': max(0, 10-total),
            'pending': [row for row in rows if row['status'] == 'reserved'], 'calls': len(rows)}


def check_budget(root, initial_pending=None):
    current = budget_snapshot(root)
    if initial_pending is None:
        retained = read(Path(root) / 'retained-reservations.json')
        require(retained.get('database_mutated') is False, 'reservation review must be read-only')
        records = retained['records']
        require(len(records) == 2 and all(row['classification'] == 'closed_request_cost_unknown' for row in records),
                'expected exactly the two previously reviewed unknown reservations')
        initial_pending = sorted((row['reservation'] for row in records), key=lambda row: row['id'])
    require(current['pending'] == initial_pending,
            'new or changed unknown reservation; stop for accounting review without releasing charges')
    return current


def validate_config(config, root, runtime_sha256, parent_config):
    require(config.get('collaboration_source_sha256') == runtime_sha256, 'configuration runtime changed')
    require(config.get('collaboration_evolution') == parent_config, 'configuration parent changed')
    require(config.get('allow_live') is True and config.get('monetary_limits_disabled') is False, 'live budget guards missing')
    require(config.get('transport_recoveries') == 0 and config.get('budget_cny') == 2, 'episode resource bounds changed')
    require(config.get('shared_budget') == {'path': str(Path(root) / 'budget.sqlite'), 'bucket': 'batch',
                'total_limit_cny': 10, 'bucket_limit_cny': 10}, 'shared budget configuration changed')
    for key in ('solver_reasoning_effort', 'role_reasoning_effort', 'output_recovery_reasoning_effort'):
        require(config.get(key) == 'low', 'reasoning effort must remain low')
    for key, value in read(Path(root) / 'low-effort-profile.json')['runtime_overrides'].items():
        require(config.get(key) == value, 'frozen low effort setting changed: ' + key)


def validate_saved_episode(directory, row, task, runtime_sha256, parent_config, root):
    directory = Path(directory)
    names = ('result.json', 'controller.json', 'config.json', 'task.json')
    require(all((directory / name).is_file() for name in names), 'incomplete prior validation episode; do not replay: ' + directory.name)
    result, snapshot, config, saved_task = [read(directory / name) for name in names]
    require(result.get('task_id') == row['id'] == snapshot.get('taskId') and saved_task == task, 'prior validation identity changed')
    require(result.get('phase') == 'graded' or result.get('recovered_grading') is True, 'prior validation is not finalized')
    require(snapshot.get('halted') and any(event.get('type') == 'halt' and event.get('reason') == snapshot['halted']
                for event in snapshot.get('events', [])), 'prior validation lacks terminal controller')
    validate_config(config, root, runtime_sha256, parent_config)
    require(snapshot.get('collaborationEvolution') == parent_config, 'prior validation ran a different parent')
    return {'directory': str(directory), 'task_id': row['id'], 'result': result,
            'proofs': {name: digest(directory / name) for name in names}}


def validate_candidate(previous, learning, registry):
    require(previous.get('finished') and previous.get('status') in ('blocked_local_coverage', 'finished_blocked_sampling',
            'finished_blocked_coverage', 'stopped'), 'r2 is not at a completed recoverable boundary')
    require(learning.get('status') == 'candidate_recorded' and not learning['candidate'].get('unchanged'), 'no recorded changed candidate')
    identity = learning['candidate']['id']
    candidate = registry['versions'][identity]
    require(registry['active'] == candidate['parent'] and not candidate.get('quarantined'), 'candidate is stale, published or quarantined')
    require(not any(row.get('action') == 'promote' and row.get('to') == identity for row in registry.get('history', [])),
            'candidate was already published')
    return candidate


def reject_prior_paid_worker(root):
    path = Path(root) / 'evaluation-r2/background-state.json'
    if path.exists():
        state = read(path)
        require(not any(job.get('attempts') for job in state.get('jobs', {}).values()),
                'prior paid evaluation exists; do not duplicate it in a new workspace')


def preflight(root=R, process_alive=alive):
    root = Path(root)
    require(not (root / 'USER-STOP.json').exists(), 'user stop retained')
    launch = read(root / 'launch-r2.json')
    require(not process_alive(launch['pid']), 'old r2 process is still alive')
    auth = read(root / 'authorization.json')
    require(auth.get('status') == 'approved' and auth.get('budget_cny') == 10 and auth.get('reasoning_effort') == 'low',
            'existing finite 10 CNY authorization changed')
    reject_prior_paid_worker(root)
    account = check_budget(root)
    return launch, account


def run(check_only=False):
    require(str(R) == REMOTE_ROOT, 'continuation only runs in the authorized remote experiment directory')
    launch, account = preflight()
    previous = read(R / 'live-status-r2.json')
    learning = read(R / 'batch-learning-r2/status.json')
    lock = cli('lock')['sha256']
    require(lock == read(R / 'source-lock-r2.json')['sha256'], 'frozen runtime changed')
    registry = cli('status', '--registry', str(R / 'registry-r2'))
    candidate = validate_candidate(previous, learning, registry)
    baseline = cli('runtime-config', '--registry', str(R / 'registry-r2'), '--mode', 'enforce')
    cfg = read(R / 'model-config-r2.json')
    validate_config(cfg, R, lock, baseline['config'])
    manifest = read(R / 'manifest.json')
    validation = [row for row in manifest['tasks'] if row['split'] == 'validation']
    require(len(validation) == 4 and len({row['id'] for row in validation}) == 4, 'fixed four validation tasks required')
    require(not set(row['id'] for row in validation).intersection(candidate['training_tasks']), 'training leakage')
    tasks = {}
    for row in manifest['tasks']:
        path = B / 'OSWorld/evaluation_examples/examples' / row['domain'] / (row['id'] + '.json')
        require(digest(path) == row['task_sha256'], 'benchmark task changed')
        task = read(path)
        require(task['instruction'] == row['instruction'], 'benchmark instruction changed')
        tasks[row['id']] = task
    reused = []; missing = []
    for index, row in enumerate(validation, 1):
        directory = R / ('validation-source-r2-' + str(index))
        if directory.exists():
            reused.append(validate_saved_episode(directory, row, tasks[row['id']], lock, baseline['config'], R))
        else: missing.append((index, row))
    if check_only:
        summary = {'status': 'continuation_preflight_passed', 'previous_pid': launch['pid'],
                   'candidate_id': candidate['id'], 'accounting': account, 'reused_validation': reused,
                   'missing_validation_task_ids': [row['id'] for _, row in missing],
                   'training_replayed': False, 'learning_replayed': False, 'api_calls': 0, 'gui_actions': 0}
        print(json.dumps(summary, ensure_ascii=False))
        return summary
    immutable = {str(path): digest(path) for path in (R / 'live-status-r2.json', R / 'batch-learning-r2/status.json',
                  R / 'model-config-r2.json', R / 'manifest.json', R / 'source-lock-r2.json')}
    W = R / 'continuation-r2'
    W.mkdir(exist_ok=False)
    state = {'status': 'preflight', 'started': time.time(), 'previous_pid': launch['pid'], 'candidate_id': candidate['id'],
             'budget_limit_cny': 10, 'accounting': account, 'reused_validation': reused, 'new_results': [],
             'training_replayed': False, 'learning_replayed': False, 'original_file_hashes': immutable}
    save(W / 'status.json', state)
    try:
        sys.path[:0] = [str(R / 'runtime-r2/yz_source'), str(B / 'OSWorld')]
        from python.suz_agent import SUZAgent
        from python.run_osworld import run_task
        from python.main_workflow_trace import freeze_main_trace
        from desktop_env.desktop_env import DesktopEnv
        from PIL import Image
        def check():
            require(not (R / 'USER-STOP.json').exists(), 'user stop retained')
            require(all(digest(Path(path)) == value for path, value in immutable.items()), 'original frozen progress changed')
            state['accounting'] = check_budget(R, account['pending'])
            require(state['accounting']['remaining_cny'] > 0, 'original shared budget exhausted')
        def episode(row, label, version=None):
            check()
            out = W / label; out.mkdir(exist_ok=False)
            config = copy.deepcopy(cfg); config['task_id'] = row['id']
            if version: config['collaboration_evolution'] = version['config']
            save(out / 'config.json', config); save(out / 'task.json', tasks[row['id']])
            state.update(status=label, current_task=row['id']); save(W / 'status.json', state)
            agent = env = None
            try:
                env = DesktopEnv(provider_name='docker', path_to_vm=str(B / 'vm/Ubuntu.qcow2'), action_space='pyautogui',
                    cache_dir=str(out / 'cache'), headless=True, screen_size=(1920,1080), require_a11y_tree=False,
                    require_terminal=False, recording_update='off')
                env.provider.container.rename('jz-continue-' + str(os.getpid()) + '-' + label)
                save(out / 'container.json', {'id': env.provider.container.id, 'name': env.provider.container.name})
                for attempt in range(45):
                    pixels = list(Image.open(io.BytesIO(env.controller.get_screenshot())).convert('RGB').resize((80,45)).getdata())
                    if attempt >= 4 and sum(max(p)<16 for p in pixels)/len(pixels)<.95 and len(set(pixels))>64: break
                    time.sleep(2)
                else: raise TimeoutError('desktop unavailable')
                agent = SUZAgent(config, out, node=NODE)
                result = run_task(agent, env, tasks[row['id']], out)
                state['new_results'].append({'label': label, **result})
            finally:
                if agent is not None: agent.close()
                if env is not None: env.close()
                state['accounting'] = budget_snapshot(R); save(W / 'status.json', state)
            check()
            require(not (result.get('error') and result.get('model_requests',0)==0), 'pre-model engineering failure')
            for trace in sorted((out / 'main-workflow-traces').glob('F*')):
                try: freeze_main_trace(out, trace.name, out / ('frozen-' + trace.name))
                except ValueError: pass
            return out
        # Existing directories are never replayed. Complete all fixed holdouts
        # regardless of raw Monitor outcome so the native audit sees the full pool.
        for index, row in missing:
            out = episode(row, 'validation-source-r2-' + str(index))
            state['reused_validation'].append(validate_saved_episode(out, row, tasks[row['id']], lock, baseline['config'], R))
            save(W / 'status.json', state)
        require(len(state['reused_validation']) == 4, 'validation collection incomplete')
        save(W / 'model-config.json', cfg)
        suite = {'schema_version': 1, 'local_cases': [], 'task_cases': []}
        for index, row in enumerate(validation):
            file = W / ('heldout-' + str(index) + '.json'); save(file, tasks[row['id']])
            suite['task_cases'].append({'case_id': 'heldout-' + str(index), 'task_id': row['id'], 'adapter': 'osworld',
                'task_file': str(file), 'config_file': str(W / 'model-config.json'), 'interaction_authorized': True,
                'intervention_scope': 'main_workflow', 'environment': {'provider_name': 'docker',
                    'path_to_vm': str(B / 'vm/Ubuntu.qcow2'), 'cache_dir': str(W / 'eval-cache'), 'headless': True,
                    'screen_size': [1920,1080], 'recording_update': 'off'}})
        save(W / 'suite.json', suite)
        save(W / 'background.json', {'schema_version': 1, 'registry': str(R / 'registry-r2'), 'workspace': str(W / 'evaluation'),
            'python': str(B / '.venv/bin/python'), 'node': NODE, 'suite': str(W / 'suite.json'), 'budget_cny': 10,
            'per_case_budget_cny': 2, 'max_jobs': 1, 'poll_seconds': 5, 'case_timeout_seconds': 1200,
            'cost_ratio_limit': 1.05, 'allow_live': True})
        check(); state['status'] = 'evaluating'; save(W / 'status.json', state)
        with (W / 'evaluation.stdout.log').open('xb') as stdout, (W / 'evaluation.stderr.log').open('xb') as stderr:
            subprocess.run([NODE, str(R / 'evaluate_batch_continue_r2.mjs'), candidate['id']], check=True, stdout=stdout, stderr=stderr)
        evaluation = read(W / 'evaluation-result.json'); state['evaluation'] = evaluation
        from evaluation_plan import build_evaluation_plan,inspect_native_coverage
        plan=build_evaluation_plan(registry['versions'][candidate['parent']],candidate)
        save(W/'coverage-diagnostics.json',[inspect_native_coverage(plan,path)
            for path in (W/'evaluation').rglob('coverage.json')])
        check()
        if evaluation['status'] == 'promoted':
            active = cli('runtime-config', '--registry', str(R / 'registry-r2'), '--mode', 'enforce')
            require(active['registry_version_id'] == candidate['id'], 'published version mismatch')
            out = episode(validation[-1], 'inheritance', active)
            snapshot = read(out / 'controller.json')
            require(snapshot['collaborationEvolution']['version_id'] == active['config']['version_id'], 'inheritance did not load published version')
            save(W / 'inheritance.json', {'version_id': active['registry_version_id'], 'config_id': active['config']['version_id'],
                'loaded': True, 'new_generalization_evidence': False})
        state['status'] = 'finished_' + evaluation['status']
    except BaseException as error:
        state.update(status='stopped', error_type=type(error).__name__, error=str(error)[:6000]); traceback.print_exc()
    finally:
        state.update(accounting=budget_snapshot(R), finished=time.time()); save(W / 'status.json', state)
    print(json.dumps(state, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    run(check_only=args.check_only)
