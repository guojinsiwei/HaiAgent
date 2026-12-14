"""Repair the Recuris GPT OpenSSL trial and stage one fresh attempt."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace


def read(file):
    return json.loads(file.read_bytes())


def put(file, contents):
    temporary = file.with_suffix(file.suffix + '.next')
    temporary.write_text(contents, encoding='utf-8')
    temporary.replace(file)


def write(file, value):
    put(file, json.dumps(value, indent=2) + '\n')


def edit(file, previous, replacement):
    contents = file.read_text()
    if contents.count(previous) != 1:
        raise ValueError(f'Unexpected source at {file.name}')
    put(file, contents.replace(previous, replacement))


def digest(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


STOP_HELPER = '''def stop_owned_sidecar(cid, owner):
    def running():
        inspected = docker('inspect', cid, timeout=30, check=False)
        if inspected.returncode:
            error = inspected.stderr.lower()
            if cid.lower() in error and any(text in error for text in ('no such object', 'no such container')):
                return False
            inspected.check_returncode()
        document = json.loads(inspected.stdout)[0]
        if document['Id'] != cid or document['Config']['Labels'].get('paired36.proxy.owner') != owner:
            raise RuntimeError('Proxy container ownership changed')
        return document['State']['Running']

    for _ in range(2):
        if not running():
            return
        try:
            docker('stop', '--timeout', '2', cid, timeout=30)
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
            # Docker can complete the stop after the CLI exits. Reinspect the
            # exact owned sidecar, then retry at most once if it is still running.
            continue
        return
    if running():
        raise RuntimeError('Owned proxy container still running after cleanup retries')


'''


def offline_test(file):
    spec = importlib.util.spec_from_file_location('repaired_proxy', file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    owned = SimpleNamespace(returncode=0, stdout=json.dumps([{
        'Id': 'fixture', 'Config': {'Labels': {'paired36.proxy.owner': 'owner'}}, 'State': {'Running': True},
    }]))
    gone = SimpleNamespace(returncode=1, stderr='Error: No such object: fixture')
    timeout = subprocess.TimeoutExpired(['docker', 'stop'], 30)

    def check(script, routes, failure=None):
        calls = []
        replies = iter(script)

        def docker(*args, **options):
            calls.append(args[0])
            result = next(replies)
            if isinstance(result, Exception):
                raise result
            return result

        module.docker = docker
        try:
            module.stop_owned_sidecar('fixture', 'owner')
        except RuntimeError as error:
            if failure is None or failure not in str(error):
                raise
        else:
            assert failure is None
        assert calls == routes

    check([owned, timeout, gone], ['inspect', 'stop', 'inspect'])
    check([owned, timeout, owned, None], ['inspect', 'stop', 'inspect', 'stop'])
    check([owned, timeout, owned, timeout, owned], ['inspect', 'stop', 'inspect', 'stop', 'inspect'], 'still running')
    wrong = SimpleNamespace(returncode=0, stdout=owned.stdout.replace('"owner"', '"other"'))
    check([wrong], ['inspect'], 'ownership changed')


def stage(source, root):
    task = 'openssl-selfsigned-cert'
    protocol = read(source / 'protocol.json')
    assert (protocol['model'], protocol['endpoint']) == ('gpt-6.1-sol', 'https://api.relaycore.cn/v1/responses')
    assert protocol['source_trees']['recuris'].startswith('64b623381cde')
    history = read(source / 'health.json')
    old = next(row for row in history['rows'] if row['task'] == task and row['arm'] == 'recuris')
    assert history['state'] == 'finished' and old['state'] == 'engineering_failure'
    assert old['result']['exception_type'] == 'TimeoutExpired'
    assert old['result']['budget_stop']['reason'] == 'budget_wait_aborted'
    verdict = read(Path(old['result']['trial']) / 'result.json')
    assert "'docker', 'stop'" in verdict['exception_info']['exception_message']
    seal = read(source / 'ready.json')
    assert seal['passed']
    root.mkdir(mode=0o700)
    for name, expected in seal['files'].items():
        assert digest(source / name) == expected, name
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        os.link(source / name, target)
    for name in ('dependencies', 'dependency-cache', 'incoming', 'image-cache', 'venv'):
        (root / name).symlink_to((source / name).resolve(), target_is_directory=True)
    for name in ('image-admissions', 'environment-locks'):
        (root / name).mkdir()
        shutil.copyfile(source / name / f'{task}.json', root / name / f'{task}.json')
    shutil.copyfile(source / 'GPT-SMOKE.json', root / 'GPT-SMOKE.json')
    row = dict(task=task, arm='recuris', stage='first', job='tb2-rcgpt-recuris-openssl-fresh', state='pending')
    budget = read(source / 'budget-profile.json')
    assert [budget[k] for k in ('solver_seconds', 'requests_per_task', 'tools_per_task', 'task_limit_microcny')] == [7200, 400, 600, 20000000]
    budget.update(campaign_limit_microcny=20_000_000, jobs=[row['job']])
    experiment = dict(read(source / 'experiment.json'), task_count=1, trial_count=1, campaign_cny=20)
    protocol['budget']['campaign_cny'] = 20
    protocol.update(selection=[task], experiment=experiment, total_trials=1, max_trials_with_retry=1,
                    fresh_retry_of=dict(run=str(source), job=old['job'], attempt=old['attempt_id']))
    tasks = read(source / 'tasks.json')
    tasks['tasks'] = [entry for entry in tasks['tasks'] if entry['name'] == task]
    for name, data in {'tasks.json': tasks, 'claimed-pending.json': dict(rows=[row]), 'budget-profile.json': budget,
                       'experiment.json': experiment, 'protocol.json': protocol,
                       'disk-reservations.json': {task: read(source / 'disk-reservations.json')[task]}}.items():
        write(root / name, data)
    put(root / 'experiment.py', f'''import json

def validate_protocol(root):
    def read(name):
        return json.loads((root / name).read_bytes())
    assert read('experiment.json') == read('protocol.json')['experiment'] == {experiment!r}
    assert [task['name'] for task in read('tasks.json')['tasks']] == [{task!r}]
    assert read('claimed-pending.json')['rows'] == [{row!r}]
''')
    campaign = root / 'campaign.py'
    edit(campaign, 'port=55925', 'port=55935')
    edit(campaign, 'total_trials=12,retry_batches=0', 'total_trials=1,retry_batches=0')
    anchor = "    out['budget_stop']=local_stop"
    edit(campaign, anchor, anchor + "\n    if local_stop.get('reason')=='budget_wait_aborted' and not out['budget_exhausted']:\n"
         "        out['engineering_clean']=False")
    sidecar = root / 'surf3_sidecar.py'
    anchor = '@contextlib.contextmanager\ndef sidecar('
    edit(sidecar, anchor, STOP_HELPER + anchor)
    edit(sidecar, "        output=docker('inspect',cid,check=False)\n        if output.returncode==0:\n"
                  "            assert json.loads(output.stdout)[0]['Config']['Labels']['paired36.proxy.owner']==owner\n"
                  "            docker('stop','--timeout','2',cid,timeout=15)", '        stop_owned_sidecar(cid,owner)')
    offline_test(sidecar)
    write(root / 'ready.json', dict(passed=True, files={name: digest(root / name) for name in (*seal['files'], 'GPT-SMOKE.json')}))
    subprocess.run([root / 'venv/bin/python', '-B', root / 'campaign.py'], cwd=root, check=True, timeout=180)
    write(root / 'validation.json', dict(passed=True, paid_calls=0, offline_cleanup_cases=4, fresh_from=old['attempt_id']))


if __name__ == '__main__':
    stage(*[Path(arg).resolve() for arg in sys.argv[1:]])
