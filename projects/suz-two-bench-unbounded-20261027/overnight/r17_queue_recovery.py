"""One repair transition for known failures of older releases; no model calls."""
import hashlib
import json
from pathlib import Path
import time


def read(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.known-r17.tmp')
    temporary.write_text(json.dumps(value, indent=2))
    temporary.replace(path)


def eligible(error, deployment, result, directory):
    if result.get('grading_recovery'):
        return False
    syntax = ['only direct GUI calls allowed', 'total GUI wait exceeds',
              'wait must be between 0 and', 'GUI batch size exceeded',
              'malformed node or string']
    if any(term in error for term in syntax):
        return True
    if 'Too many levels of symbolic links' in error:
        return True
    if 'Plan Generation Failed' in error:
        # Do not retry a genuine planner failure merely because it failed.
        text = directory / 'method-service-error.txt'
        return text.exists() and 'Too many levels of symbolic links' in text.read_text()
    dep_error = str(deployment.get('error', ''))
    if 'Worker execution deadline exceeded' in dep_error:
        return not (directory / 'execution.json').exists() and not (directory / 'agent_response.json').exists()
    if 'Reddit login frontend not ready' in dep_error:
        return True
    if 'test_role_upgrade.py' in dep_error and 'timed out' in dep_error:
        return True
    if ('ReadTimeout' in dep_error and 'UnixHTTPConnectionPool' in dep_error
            and not deployment.get('worker')):
        return True
    return False


def observe_quota_hold(queue, jobs, state):
    """A provider circuit breaker inside the finite queue, never a GPT monitor."""
    hold = queue / 'control/provider-hold.json'
    if hold.exists():
        return
    for key, row in state['rows'].items():
        if row['stage'] != 'running' or not row.get('execution_release'):
            continue
        job = jobs[int(key)]
        suffix = 'runs/suz' if job['method'] == 'suz' else job['method'] + '/runs/' + job['method']
        directory = Path(row['execution_release']) / 'environments' / job['benchmark'] / suffix / job['task']
        diagnostic = directory / 'transport-error.json'
        if not diagnostic.exists() or diagnostic.stat().st_mtime < row['started']:
            continue
        error = read(diagnostic)
        try:
            detail = json.loads(error.get('message', '{}')).get('error', {})
        except (TypeError, ValueError, AttributeError):
            continue
        if error.get('status') == 429 and detail.get('type') == 'insufficient_quota':
            save(hold, dict(time=time.time(), status=429, error_type='insufficient_quota',
                            reason='Current provider explicitly reports exhausted quota; preserve pending requests and budgets',
                            source=str(diagnostic), model_calls=0, no_account_switch=True))
            return


def apply(queue, jobs, state):
    observe_quota_hold(queue, jobs, state)
    owner = queue.parent
    baseline = owner / 'gui-methods-r17-20261028/opencua-r1'
    suz = owner / 'suz-r17-20261028'
    if not (read(baseline.parent / 'validated.json').get('passed') and
            read(suz / 'validated.json').get('passed')):
        return []
    overrides = read(queue / 'control/run-root-overrides.json')
    selected = []
    for key, row in list(state['rows'].items()):
        if row['stage'] != 'engineering_failure' or key == '249' or row.get('r17_repair_admitted'):
            continue
        job = jobs[int(key)]
        original = Path(row.get('execution_release', ''))
        target = suz if job['method'] == 'suz' else baseline
        if not original.is_absolute() or not original.resolve().is_relative_to(owner.resolve()) or original.resolve() == target.resolve():
            continue
        suffix = 'runs/suz' if job['method'] == 'suz' else job['method'] + '/runs/' + job['method']
        directory = original / 'environments' / job['benchmark'] / suffix / job['task']
        deployment = read(directory / 'deployment.json')
        result = read(directory / 'result.json')
        error = str(row.get('error', '')) + ' ' + str(result.get('agent_status', '')) + ' ' + str(deployment.get('error', ''))
        if not eligible(error, deployment, result, directory):
            continue
        if 'Worker execution deadline exceeded' in str(deployment.get('error', '')):
            try:
                import docker
                container = docker.from_env(timeout=5).containers.get(deployment['worker'])
                if container.labels.get('owner') != owner.name or container.status not in ['exited', 'dead']:
                    continue
            except docker.errors.NotFound:
                pass
            except Exception:
                continue
        proof = dict(time=time.time(), job=job, prior_queue_record=row,
                     original_directory=str(directory),
                     original_result_sha256=hashlib.sha256((directory / 'result.json').read_bytes()).hexdigest() if (directory / 'result.json').exists() else None,
                     reason='Known older-release fault, independently validated r17 repair, at most one transition',
                     original_budget_unchanged=True, no_task_hints=True, model_calls=0)
        archive = queue / 'engineering-repair-history/r17-known-transition' / (key + '.json')
        save(archive, proof)
        state['rows'][key] = {**row, 'stage': 'pending', 'r17_repair_admitted': True,
                              'engineering_repair_revision': 'r17', 'error': None,
                              'score': None, 'previous_failure_record': str(archive)}
        overrides['/'.join([job['method'], job['benchmark'], job['task']])] = dict(
            root=str(target), validation=str(target / 'validated.json') if job['method'] == 'suz' else str(target.parent / 'validated.json'),
            revision='r17', admitted=time.time())
        selected.append(key)
    if selected:
        save(queue / 'control/run-root-overrides.json', overrides)
        save(queue / 'control' / ('r17-known-transition-' + str(time.time_ns()) + '.json'),
             dict(selected=selected, model_calls=0, original_budgets_unchanged=True))
    return selected
