"""Stage the original V7 and the archived eight TB2 environments on 236."""
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile

HOME = Path('/mnt/sdb/home/lizh639')
ENV = HOME / 'tb2-hld-v7-count-evidence-eight-7dbec88c91fe-9741744785ec-runtime-lock1'
OLD = HOME / 'tb2-hld-v7-iteration-paired10-4322b7a736c3-c631eb8533e1-quota-retry1'
ROOT = HOME / 'tb2-v7-relaycore-flash-eight-20261205'
SCRIPTS = Path(__file__).resolve().parent
ENDPOINT = 'https://api.relaycore.cn/v1/messages'
KEY = 'RELAYCORE_API_KEY'


def read(path):
    return json.loads(path.read_text())


def write(path, doc):
    path.write_text(json.dumps(doc, indent=2) + '\n')


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def transform(text, changes):
    for old, new in changes:
        if old not in text:
            raise ValueError('Unexpected historical code: ' + old)
        text = text.replace(old, new)
    return text


def prepare():
    seals = read(ENV / 'ready.json')['files']
    original = read(OLD / 'algorithm-source-lock.json')['arms']['hld-old']
    tree = hashlib.sha256(json.dumps(original['sources'], separators=(',', ':')).encode()).hexdigest()
    assert tree.startswith('7dbb64bfec26')
    assert sha(OLD / 'hld-old.tar.gz') == read(OLD / 'ready.json')['files']['hld-old.tar.gz']
    assert all(sha(ENV / name) == val for name, val in seals.items())
    partial = ROOT.exists()
    if partial:
        assert all(not (ROOT/n).exists() for n in ('ready.json','launch-once.marker','admissions.json','validation.json'))
        assert (ROOT/'hld-old.tar.gz').is_file() and (ROOT/'venv').resolve() == (ENV/'venv').resolve()
    else:
        ROOT.mkdir(mode=0o700)
    excluded = {'hld-new.tar.gz', 'launch_private.py'}
    files = set(seals) - excluded
    for name in files:
        shutil.copy2(ENV / name, ROOT / name)
    if not partial:
        for name in ('dependencies', 'dependency-cache', 'image-cache', 'environment-locks'):
            subprocess.run(['cp', '-a', '--reflink=auto', ENV / name, ROOT / name], check=True)
        (ROOT / 'venv').symlink_to((ENV / 'venv').resolve(), target_is_directory=True)
    else:
        for name in ('dependencies/network_proxy.py','dependencies/ready.json'):
            shutil.copy2(ENV/name,ROOT/name)
    rows = read(ROOT / 'claimed-pending.json')['rows']
    tasks = [r['task'] for r in rows]
    for row in rows:
        row.update(arm='hld-old', job='tb2-relaycore-v7-' + row['task'])
    assert len(rows) == len(set(tasks)) == 8
    historical = read(ROOT / 'historical-control.json')['tasks']
    assert {r['name'] for r in historical} == set(tasks)
    for control in historical:
        arm = read(HOME / control['baseline']['campaign'] / 'algorithm-source-lock.json')['arms']['hld-old']
        assert original['sources'] == arm['sources']
    write(ROOT / 'claimed-pending.json', {'rows': rows})
    write(ROOT / 'algorithm-source-lock.json', dict(original, arms={'hld-old': original}))
    profile = read(ROOT / 'budget-profile.json')
    profile.update(endpoint=ENDPOINT, jobs=[r['job'] for r in rows],
                   rate_basis='Matched historical conservative reservation, CNY per million: uncached/write 2, cache read 0.04, output 8. Provider invoice separate.')
    assert (profile['campaign_limit_microcny'], profile['task_limit_microcny'], profile['requests_per_task'],
            profile['tools_per_task'], profile['solver_seconds']) == (160000000, 20000000, 400, 600, 7200)
    write(ROOT / 'budget-profile.json', profile)
    experiment = dict(read(ROOT / 'experiment.json'), concurrency=3)
    write(ROOT / 'experiment.json', experiment)
    protocol = read(ROOT / 'protocol.json')
    protocol.pop('candidate_source_tree')
    protocol.update(arms=[original['method']], source_by_arm={'hld-old': original['method']},
                    source_trees={'hld-old': tree}, experiment=experiment,
                    concurrency={'total': 3, 'per_method': 3}, endpoint=ENDPOINT,
                    comparison='Frozen V7 on RelayCore vs archived frozen V7 on original TaoToken route.')
    plan = ROOT / 'experiment.py'
    plan.write_text(transform(plan.read_text(), [("'hld-new'", "'hld-old'"), ("'concurrency': 8", "'concurrency': 3")]))
    for name, patches in {
        'campaign.py': [('PORT=33581', 'PORT=33852'), ('port=55943', 'port=55852'), ('len(active)>=8', 'len(active)>=3'),
                        ('total_concurrency=8', 'total_concurrency=3'), ('TAOTOKEN_API_KEY', KEY)],
        'host_agent.py': [('TAOTOKEN_API_KEY', KEY)],
        'queue_policy.py': [('>=8', '>=3'), ('<8', '<3')],
        'tb_capacity_policy.py': [('>=8', '>=3')],
        'model_proxy.py': [('api.taotoken.net', 'api.relaycore.cn'), ('/token/v1/messages', '/v1/messages')],
        'dependencies/network_proxy.py': [('api.taotoken.net', 'api.relaycore.cn')],
    }.items():
        target = ROOT / name
        target.write_text(transform(target.read_text(), patches))
    deps = read(ROOT / 'dependencies/ready.json')
    if 'network_proxy.py' in deps['files']:
        deps['files']['network_proxy.py'] = sha(ROOT/'dependencies/network_proxy.py')
    write(ROOT/'dependencies/ready.json', deps)
    changed = {
        'kz/container-run.mjs': [('TAOTOKEN_API_KEY', KEY), ('https://api.taotoken.net/token/v1/messages', ENDPOINT)],
        'kz/route.patch.yml': [('TAOTOKEN_API_KEY', KEY), ('https://api.taotoken.net/token', 'https://api.relaycore.cn'),
                               ('TaoToken Token Plan', 'RelayCore DeepSeek')],
        'kz/route-audit.mjs': [('TAOTOKEN_API_KEY', KEY), ('https://api.taotoken.net/token/v1/messages', ENDPOINT),
                               ("try{const response=await nativeFetch(input,{...init,redirect:'error'})",
                                "headers.delete('x-api-key');headers.set('authorization','Bearer '+process.env.RELAYCORE_API_KEY);\n  try{const response=await nativeFetch(input,{...init,headers,redirect:'error'})")],
    }
    mods, sources, provider, proof = set(), {}, None, None
    runtime = ROOT/'hld-old.tar.gz'
    with tarfile.open(OLD/runtime.name, 'r|gz') as parent, tarfile.open(str(runtime), 'w|gz', compresslevel=2) as out:
        for member in parent:
            data = parent.extractfile(member) if member.isfile() else None
            name = member.name
            if name in changed:
                value = transform(data.read().decode(), changed[name]).encode()
                member.size = len(value)
                data = io.BytesIO(value)
                mods.add(name)
            elif name.startswith('hld-old/src/') and member.isfile():
                value = data.read()
                sources[name.removeprefix('hld-old/src/')] = hashlib.sha256(value).hexdigest()
                data = io.BytesIO(value)
            elif name in ('kz/provider-guard.mjs', 'kz/pilot-source-lock.json'):
                value = data.read()
                if name.endswith('.json'):
                    proof = json.loads(value)
                else:
                    provider = hashlib.sha256(value).hexdigest()
                data = io.BytesIO(value)
            out.addfile(member, data)
    assert mods == set(changed) and sources == original['sources'] and proof['sources'] == sources
    assert proof['method'] == original['method'] and provider
    protocol['shared_provider_guard_sha256'] = provider
    write(ROOT/'protocol.json', protocol)
    write(ROOT/'protocol-recovery-lock.json', {'source': str(OLD/'hld-old.tar.gz'), 'frozen_guard_sha256': provider})
    for name in ('native-smoke.mjs', 'dispatch.py'):
        shutil.copy2(SCRIPTS / name, ROOT / name)
    files |= {runtime.name, 'native-smoke.mjs', 'dispatch.py'}
    write(ROOT/'ready.json', {'passed': True, 'files': {n: sha(ROOT/n) for n in sorted(files)}})
    subprocess.run([ROOT/'venv/bin/python', ROOT/'campaign.py'], cwd=ROOT, check=True)
    write(ROOT/'validation.json', {'passed': True, 'v7_tree': tree, 'archive': str(OLD), 'changed_runtime_paths': sorted(mods),
                                  'solver_modules_verified': len(sources), 'environment': str(ENV), 'endpoint': ENDPOINT,
                                  'model': 'deepseek-flash', 'limits': experiment, 'selected': tasks})
    print(ROOT)


if __name__ == '__main__':
    prepare()
