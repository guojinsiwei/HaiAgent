"""Stage a fresh Delta arm against an existing GPT Recuris task selection."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

def read(path):
    return json.loads(path.read_bytes())


def put(path, text):
    staged = path.with_suffix(path.suffix + '.next')
    staged.write_text(text, encoding='utf-8')
    staged.replace(path)


def metadata(path, value):
    put(path, json.dumps(value, indent=2) + '\n')


def replace(path, old, new):
    content = path.read_text()
    if content.count(old) != 1:
        raise ValueError(f'Unexpected source for {path.name}: {old}')
    put(path, content.replace(old, new))


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def stage(source, root):
    protocol = read(source / 'protocol.json')
    experiment = read(source / 'experiment.json')
    seal = read(source / 'ready.json')
    pinned = read(source / 'algorithm-source-lock.json')['arms']['hld-new']
    model = protocol['model']
    endpoint = protocol['endpoint']
    assert (model, endpoint) == ('gpt-6.1-sol', 'https://api.relaycore.cn/v1/responses')
    assert protocol['source_trees']['hld-new'] == protocol['candidate_source_tree']
    assert protocol['candidate_source_tree'].startswith('5e342ae55aae')
    assert hashlib.sha256(json.dumps(pinned['sources'], sort_keys=True, separators=(',', ':')).encode()).hexdigest() == protocol['candidate_source_tree']
    assert seal['passed'] and read(source / 'validation.json')['passed']
    rows = read(source / 'claimed-pending.json')['rows']
    assert protocol['selection'] == [row['task'] for row in rows]
    assert all(row['arm'] == 'recuris' and row['state'] == 'pending' for row in rows)
    smoke = read(source / 'GPT-SMOKE.json')
    assert smoke['passed'] and (smoke['model'], smoke['endpoint']) == (model, endpoint)
    for name, expected in seal['files'].items():
        assert digest(source / name) == expected, name

    root.mkdir(mode=0o700)
    for name in seal['files']:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        os.link(source / name, target)
    for name in ('venv', 'dependency-cache', 'incoming', 'image-cache', 'dependencies'):
        (root / name).symlink_to((source / name).resolve(), target_is_directory=True)
    for name in ('image-admissions', 'environment-locks'):
        shutil.copytree(source / name, root / name)
    metadata(root / 'GPT-SMOKE.json', smoke)

    jobs = []
    for row in rows:
        row = dict(row, arm='hld-new', job=row['job'].replace('-recuris-', '-hld-new-', 1))
        jobs.append(row)
    metadata(root / 'claimed-pending.json', dict(rows=jobs))
    profile = read(source / 'budget-profile.json')
    assert (profile['model'], profile['endpoint']) == (model, endpoint)
    profile['jobs'] = [row['job'] for row in jobs]
    metadata(root / 'budget-profile.json', profile)
    protocol.update(arms=[pinned['method']], comparison='One Delta run per task paired with existing Recuris GPT runs',
                    reference_campaign=str(source), source_by_arm={'hld-new': pinned['method']})
    metadata(root / 'protocol.json', protocol)
    put(root / 'experiment.py', f'''import json

def validate_protocol(root):
    def read(name):
        return json.loads((root / name).read_bytes())
    assert read('experiment.json') == read('protocol.json')['experiment'] == {experiment!r}
    assert [task['name'] for task in read('tasks.json')['tasks']] == {protocol['selection']!r}
    assert read('claimed-pending.json')['rows'] == {jobs!r}
''')
    replace(root / 'campaign.py', 'port=55925', 'port=55927')
    # Before opening the rest of the shard, exercise one actual Delta task end to end up to the first settled response.
    campaign = root / 'campaign.py'
    marker = '                    if auth_pause or draining or recovery_pause or spending.get(\'halt_reason\'):break'
    replace(campaign, marker, marker + f'''
                    if row['job'] != {jobs[0]['job']!r}:
                        proof = ROOT / 'jobs' / {jobs[0]['job']!r}
                        ready = any(settlement.stat().st_size for settlement in proof.glob('*/agent/live/gpt-settlement.jsonl'))
                        if not ready or not (spending['settled_microcny'] > 0):
                            continue''')

    runner_path = 'kz/container-run.mjs'
    policy_path = 'kz/.runtime/hld-old.patch.yml'
    members = {}
    with tarfile.open(root / 'hld-new.tar.gz', 'r|gz') as archive:
        for member in archive:
            if member.name in (runner_path, policy_path):
                members[member.name] = archive.extractfile(member).read().decode()
                if len(members) == 2:
                    break
    overlay = root / 'gpt-overlay'
    runner = overlay / 'container-run.mjs'
    put(runner, members[runner_path])
    replace(runner, "'--import','/opt/kz/provider-guard.mjs','--import','/opt/kz/route-audit.mjs'",
            "'--import','/opt/kz/relay-gpt-responses.mjs'")
    replace(runner, 'https://api.relaycore.cn/v1/messages', endpoint)
    replace(runner, "'route.patch.yml'", "'gpt-route.patch.yml'")
    replace(runner, "'.runtime/hld-old.patch.yml'", "'gpt-delta.patch.yml'")
    policy = overlay / 'gpt-delta.patch.yml'
    put(policy, members[policy_path])
    replace(policy, 'provider: deepseek-official', 'provider: relaycore-gpt')
    replace(policy, 'model: deepseek-flash', f'model: {model}')
    replace(policy, 'inputPerMillion: 2', 'inputPerMillion: 3')
    replace(policy, 'cacheReadPerMillion: 0.04', 'cacheReadPerMillion: 3')
    replace(policy, 'outputPerMillion: 8', 'outputPerMillion: 15')
    replace(policy, 'priceBasis: TaoToken-20261018-shared-ledger-cache-aware', 'priceBasis: RelayCore-GPT-shared-ledger-estimate')

    names = set(seal['files']) | {str(policy.relative_to(root)), 'GPT-SMOKE.json'}
    metadata(root / 'ready.json', dict(passed=True, files={name: digest(root / name) for name in sorted(names)}))
    subprocess.run([root / 'venv/bin/python', '-B', root / 'campaign.py'], cwd=root, check=True, timeout=180)
    metadata(root / 'validation.json', dict(passed=True, paid_calls=0, model=model, endpoint=endpoint,
                   reference=str(source), candidate=protocol['candidate_source_tree']))


if __name__ == '__main__':
    stage(*[Path(value).resolve() for value in sys.argv[1:]])
