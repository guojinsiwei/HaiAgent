"""Stage the two Delta GPT tasks interrupted by invalid response identities."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def read(path):
    return json.loads(path.read_bytes())


def put(path, content):
    temporary = path.with_suffix(path.suffix + '.next')
    temporary.write_bytes(content if isinstance(content, bytes) else content.encode())
    temporary.replace(path)


def write(path, value):
    put(path, json.dumps(value, indent=2) + '\n')


def replace(path, old, new):
    content = path.read_text()
    if content.count(old) != 1:
        raise ValueError(f'Unexpected anchor in {path.name}: {old}')
    put(path, content.replace(old, new))


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def stage(source, root, node):
    local = Path(__file__).resolve().parent
    assert 'surf3' in root.name, 'The existing dispatcher selects Surf3 credentials by campaign name'
    selected = ('build-cython-ext', 'sparql-university')
    protocol = read(source / 'protocol.json')
    profile = read(source / 'budget-profile.json')
    assert (protocol['model'], protocol['endpoint']) == ('gpt-6.1-sol', 'https://api.relaycore.cn/v1/responses')
    assert protocol['candidate_source_tree'].startswith('5e342ae55aae')
    assert [profile[key] for key in ('solver_seconds', 'requests_per_task', 'tools_per_task', 'task_limit_microcny')] == [7200, 400, 600, 20_000_000]
    old = read(source / 'health.json')
    assert old['state'] == 'finished'
    originals = {}
    for task in selected:
        row = next(row for row in old['rows'] if row['task'] == task and row['arm'] == 'hld-new')
        live = Path(row['result']['trial']) / 'agent/live'
        assert read(live / 'agent-exit.json')['stopped_by'] == 'provider-stop.json'
        receipts = [json.loads(line) for line in (live / 'gpt-settlement.jsonl').read_text().splitlines()]
        assert any(item.get('reason') == 'unexpected_gpt_model_identity' for item in receipts)
        originals[task] = dict(attempt=row['attempt_id'], job=row['job'], raw_official_reward=row['result']['reward'])

    seal = read(source / 'ready.json')
    assert seal['passed']
    root.mkdir(mode=0o700)
    for name, expected in seal['files'].items():
        previous = source / name
        assert digest(previous) == expected, name
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        os.link(previous, target)
    for name in ('venv', 'dependencies', 'dependency-cache', 'incoming', 'image-cache'):
        (root / name).symlink_to((source / name).resolve(), target_is_directory=True)
    for name in ('image-admissions', 'environment-locks'):
        (root / name).mkdir()
        for task in selected:
            shutil.copyfile(source / name / f'{task}.json', root / name / f'{task}.json')
    # Reuse the same verified model route smoke receipt, not any solver state.
    if not (root / 'GPT-SMOKE.json').exists():
        shutil.copyfile(source / 'GPT-SMOKE.json', root / 'GPT-SMOKE.json')
    adapter = root / 'gpt-overlay/relay-gpt-responses.mjs'
    put(adapter, (local / adapter.name).read_bytes())
    with tempfile.TemporaryDirectory(prefix='gpt-identity-tests-') as directory:
        testdir = Path(directory)
        for name in ('relay-gpt-responses.mjs', 'spending-client.mjs', 'messages-protocol.mjs'):
            shutil.copyfile(adapter.parent / name, testdir / name)
        test = testdir / 'relay-gpt-identity.test.mjs'
        shutil.copyfile(local / test.name, test)
        execution = subprocess.run([node, '--test', test], capture_output=True, text=True, timeout=40)
        put(root / 'OFFLINE-VERIFY.log', execution.stdout + execution.stderr)
        execution.check_returncode()

    rows = [dict(task=task, arm='hld-new', stage='first', job=f'tb2-rcgpt-hld-new-fresh-{task}', state='pending') for task in selected]
    profile.update(jobs=[row['job'] for row in rows], campaign_limit_microcny=40_000_000)
    experiment = dict(read(source / 'experiment.json'), task_count=2, trial_count=2, campaign_cny=40)
    protocol['budget']['campaign_cny'] = 40
    protocol.update(experiment=experiment, selection=list(selected), total_trials=2, max_trials_with_retry=2,
                    shared_provider_guard_sha256=digest(adapter), fresh_rerun_of=originals)
    tasks = read(source / 'tasks.json')
    tasks['tasks'] = [entry for entry in tasks['tasks'] if entry['name'] in selected]
    assert [entry['name'] for entry in tasks['tasks']] == list(selected)
    for name, data in {'protocol.json': protocol, 'budget-profile.json': profile, 'experiment.json': experiment,
                       'claimed-pending.json': dict(rows=rows), 'tasks.json': tasks}.items():
        write(root / name, data)
    put(root / 'experiment.py', f'''import json

def validate_protocol(root):
    def read(name):
        return json.loads((root / name).read_bytes())
    assert read('experiment.json') == read('protocol.json')['experiment'] == {experiment!r}
    assert [task['name'] for task in read('tasks.json')['tasks']] == {list(selected)!r}
    assert read('claimed-pending.json')['rows'] == {rows!r}
''')
    run = root / 'campaign.py'
    replace(run, 'port=55927', 'port=55936')
    replace(run, 'total_trials=13,retry_batches=0', 'total_trials=2,retry_batches=0')
    # Remove the completed predecessor's first-task admission gate from the new two-task queue.
    start = run.read_text()
    first = start.index("                    if row['job'] != 'tb2-rcgpt-surf-01-hld-new-rstan-to-pystan':")
    last = start.index('                    if len(active)>=8:', first)
    put(run, start[:first] + start[last:])
    replace(run, "if item.get('event')=='request_shape':attempts+=1",
            "if item.get('event')=='request' and item.get('lease'):attempts+=1")
    replace(run, "    out['provider']=read(live/'provider-state.json')",
            "    out['provider']=read(live/'provider-stop.json') or read(live/'provider-state.json')")
    end = " or local_stop.get('reason') in ('usage_unavailable','usage_exceeds_model_ceiling'):out['engineering_clean']=False\n    return out"
    assert end in run.read_text()
    replace(run, end, end.replace('    return out', '''    if local_stop.get('reason')=='budget_wait_aborted' and not out['budget_exhausted']:
        out['engineering_clean']=False
    path=live/'gpt-settlement.jsonl'
    if path.is_file():
        try:
            physical=[json.loads(line) for line in path.read_text().splitlines()]
            fields={'inputTokens':'input_tokens','outputTokens':'output_tokens',
                    'cacheReadTokens':'cache_read_input_tokens','cacheWriteTokens':'cache_creation_input_tokens'}
            out['logical_request_usage']=dict(usage)
            usage.update({k:sum((row.get('usage') or {}).get(v,0) for row in physical) for k,v in fields.items()})
            usage['unknownUsageRequests']=sum(row.get('status')=='unknown' for row in physical)
        except (ValueError, TypeError, AttributeError):
            out.update(engineering_clean=False, usage_status='malformed_provider_receipt')
    return out'''))
    # A zero-code solver can still have been stopped by the provider wrapper.
    compile(run.read_bytes(), str(run), 'exec')
    pins = set(seal['files']) | {'GPT-SMOKE.json'}
    write(root / 'ready.json', dict(passed=True, files={name: digest(root / name) for name in sorted(pins)}))
    subprocess.run([root / 'venv/bin/python', '-B', run], cwd=root, check=True, timeout=180)
    write(root / 'validation.json', dict(passed=True, paid_calls=0, offline_identity_cases=4, originals=originals))


if __name__ == '__main__':
    stage(*[Path(arg).resolve() for arg in sys.argv[1:]])
