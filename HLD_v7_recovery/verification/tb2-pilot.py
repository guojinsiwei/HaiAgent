"""Two one-shot TB2 trials. The default only validates the local plan. --start explicitly deploys and launches."""
import argparse
import base64
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile


TASKS = ('distribution-search', 'db-wal-recovery')
CANDIDATE = 'HLD V7 outcome recovery'
BASE = Path('/mnt/sdb/home/lizh639/tb2-hld-v7-repair2-paired5-20261202')
ROOT = BASE.with_name('tb2-hld-v7-outcome-recovery-pilot2-20261202')
COMMIT = '69671fbaac6d67a7ef0dfec016cc38a64ef7a77c'
REQUIRED = {'plugin.mjs', 'full-task.mjs', 'outcome-recovery.mjs'}
SOURCE = 'hld-old/src/'
OPTS = dict(task_count=2, trial_count=2, concurrency=2, solver_seconds=7200,
            paid_attempts_per_arm_task=1, per_run_cny=20, campaign_cny=40)
PROFILE = dict(model='deepseek-flash', endpoint='https://api.taotoken.net/token/v1/messages',
               task_limit_microcny=20_000_000, requests_per_task=400, tools_per_task=600,
               solver_seconds=7200, input_ceiling_tokens=128000, max_output_tokens=16384)


def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    sha = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            sha.update(chunk)
    return sha.hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def save(path, data):
    path.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')


def pack(path):
    return base64.b64encode(path.read_bytes()).decode('ascii')


def select_history(rows):
    return {r['task']: {k: r[k] for k in ('reward', 'requests', 'tools', 'tokens', 'unknown')}
            for r in rows if r['arm'] == 'hld-old' and r['task'] in TASKS and r['state'] == 'done'}


def local_bundle():
    here = Path(__file__).resolve().parent
    candidate = here.parent
    old = candidate.parent / 'HLD_cli'
    inspection = old / 'verification/v7-repair2-20261202/runtime-inspection'
    previous = inspection.parent
    source = {p.name: pack(p) for p in sorted((candidate / 'src').glob('*.mjs'))}
    frozen = {p.name: file_hash(p) for p in (old / '.runtime/historical-baseline/src').glob('*.mjs')}
    hashes = {n: digest(base64.b64decode(v)) for n, v in source.items()}
    changed = {n for n in hashes.keys() | frozen.keys() if hashes.get(n) != frozen.get(n)}
    check(changed == REQUIRED, f'Unreviewed differences from frozen V7: {sorted(changed)}')
    overlay = (inspection / 'kz__.runtime__hld-old.patch.yml').read_text(encoding='utf-8')
    context = (inspection / 'kz__.runtime__hld-new-context.patch.yml').read_text(encoding='utf-8')
    check(all(s in overlay for s in ('/opt/hld-old/src/plugin.mjs', 'fullContextChars: 24000',
          'memoryReserveChars: 8000', 'semanticPlannerEnabled: true', 'criticEnabled: true',
          'maxRequests: 400', 'maxTools: 600', 'wallSeconds: 7200', 'limitCny: 20')), 'Old V7 policy drift')
    check('maxTokens: 4096' in context and 'headroomTokens: 16384' in context, 'DSH compaction drift')
    history = select_history(read(previous / 'status.json')['rows'])
    check(set(history) == set(TASKS) and all(r['unknown'] == 0 for r in history.values()), 'Missing comparator')
    return dict(source=source, hashes=hashes, frozen=frozen, history=history, overlay=overlay,
                context=context, hook=pack(here / 'tb2-source-proof.mjs'))


def rewrite_once(body, old, new):
    check(body.count(old) == 1, 'Unexpected template: ' + old)
    return body.replace(old, new)


def check_loader():
    """Use real Node ESM imports to check that hashing files alone cannot emit an identity receipt."""
    hook = Path(__file__).with_name('tb2-source-proof.mjs')
    with tempfile.TemporaryDirectory() as directory:
        fixture = Path(directory)
        src = fixture / 'src'
        src.mkdir()
        shutil.copy2(hook, fixture / hook.name)
        (src / 'plugin.mjs').write_text("import './full-task.mjs'\n")
        (src / 'full-task.mjs').write_text("import './outcome-recovery.mjs'\n")
        (src / 'outcome-recovery.mjs').write_text("export const ready = true\n")
        refs = {n: file_hash(src / n) for n in REQUIRED}
        save(fixture / 'pilot-source-lock.json', dict(src=str(src), method=CANDIDATE, sources=refs))
        args = ['node', '--import', (fixture / hook.name).as_uri()]
        env = dict(os.environ, PAIRED_AUDIT_DIR=directory)
        subprocess.run(args + ['-e', 'void 0'], env=env, check=True)
        check(not (fixture / 'loaded-candidate.json').exists(), 'Proof emitted without plugin import')
        subprocess.run(args + [str(src / 'plugin.mjs')], env=env, check=True)
        check(read(fixture / 'loaded-candidate.json')['loaded'] == refs, 'Native ESM proof failed')


def build_runtime(data):
    lock = dict(method=CANDIDATE, src='/opt/hld-old/src', sources=data['hashes'])
    with tarfile.open(BASE / 'runtime-final.tar.gz') as original:
        def content(name):
            return original.extractfile(name).read()
        helper = 'hld-old/scripts/restore-checkpoint.mjs'
        # Some frozen V7 archives predate this helper. Preserve its presence or absence exactly.
        lock['checkpoint_helper_sha256'] = digest(content(helper)) if helper in original.getnames() else None
        for name, expected in data['frozen'].items():
            check(digest(content(SOURCE + name)) == expected, 'Remote frozen source drift: ' + name)
        for name, reference in [('hld-old.patch.yml', data['overlay']), ('hld-new-context.patch.yml', data['context'])]:
            check(content('kz/.runtime/' + name).decode().replace('\r\n', '\n') == reference,
                  'Compared V7 overlay drift: ' + name)
        entry = content('kz/container-run.mjs').decode()
        for needle in ("HLD_PLANNER_PROTOCOL:'3'", "env.HLD_CLI_CRITIC=bundle.arm==='hld-new'?'1':'0'",
                       "env.HLD_COMPACT_ROLES=bundle.arm==='hld-new'?'1':'0'",
                       "bundle.arm==='hld-old'?['.runtime/hld-old.patch.yml']", "'.runtime/hld-new-context.patch.yml'"):
            check(needle in entry, 'Runtime setup drift: ' + needle)
        entry = rewrite_once(entry, "const args=['--use-env-proxy'", """if(bundle.arm!=='hld-old')throw Error('Unexpected pilot arm');
const args=['--use-env-proxy','--import','/opt/kz/tb2-source-proof.mjs'""")
        patch = {'kz/container-run.mjs': entry.encode(), 'kz/tb2-source-proof.mjs': base64.b64decode(data['hook']),
                 'kz/pilot-source-lock.json': json.dumps(lock).encode()}
        for n, v in data['source'].items():
            value = base64.b64decode(v, validate=True)
            check(digest(value) == data['hashes'][n], 'Source transport drift: ' + n)
            patch[SOURCE + n] = value
        with tarfile.open(ROOT / 'runtime-final.tar.gz', 'w:gz', compresslevel=2) as target:
            for member in original:
                if member.name in patch:
                    body = patch.pop(member.name)
                    info = copy.copy(member)
                    check(info.isfile(), 'Non-file replacement: ' + info.name)
                    info.size = len(body)
                    target.addfile(info, io.BytesIO(body))
                else:
                    target.addfile(member, original.extractfile(member) if member.isfile() else None)
            for name, body in patch.items():
                info = tarfile.TarInfo(name)
                info.mode, info.size = 0o644, len(body)
                target.addfile(info, io.BytesIO(body))
    with tarfile.open(ROOT / 'runtime-final.tar.gz') as built:
        for n, expected in data['hashes'].items():
            check(digest(built.extractfile(SOURCE + n).read()) == expected, 'Runtime package mismatch: ' + n)
        helper_sha = digest(built.extractfile(helper).read()) if helper in built.getnames() else None
        check(helper_sha == lock['checkpoint_helper_sha256'], 'Frozen helper drift')
    save(ROOT / 'algorithm-source-lock.json', lock)


def prepare(data):
    previous_files = read(BASE / 'ready.json')['files']
    names = [n for n in previous_files if n.endswith('.py')] + ['runtime-final.tar.gz', 'python-runtime.tar.gz', 'verifier-deps.tar.gz']
    for name in names:
        check(file_hash(BASE / name) == previous_files[name], 'Prior campaign seal mismatch: ' + name)
    history = {}
    for r in read(BASE / 'health.json')['rows']:
        if r['arm'] != 'hld-old' or r['task'] not in TASKS:
            continue
        p = Path(r['result']['trial']) / 'result.json'
        check(p.resolve().is_relative_to((BASE / 'jobs').resolve()), 'Unexpected previous result path')
        official = read(p)['verifier_result']['rewards']['reward']
        u = read(p.parent / 'agent/live/shared-state.json')
        observed = dict(reward=official, requests=u['requests'], tools=u['tools'], unknown=u['unknownUsageRequests'],
                        tokens=sum(u[k] for k in ('inputTokens', 'outputTokens', 'cacheReadTokens', 'cacheWriteTokens')))
        check(r['state'] == 'done' and observed == data['history'][r['task']], 'Comparator changed: ' + r['task'])
        history[r['task']] = dict(**observed, official_result=str(p), sha256=file_hash(p))
    check(set(history) == set(TASKS), 'Incomplete official comparator')
    profile = read(BASE / 'budget-profile.json')
    check(all(profile.get(k) == v for k, v in PROFILE.items()), 'Prior budget/route drift')
    protocol = read(BASE / 'protocol.json')
    check(protocol['commit'] == COMMIT and protocol['temperature'] == 0 and protocol['thinking'] is False, 'Protocol drift')
    ROOT.mkdir()
    for name in names:
        if name != 'runtime-final.tar.gz':
            shutil.copy2(BASE / name, ROOT / name)
    (ROOT / 'venv').symlink_to((BASE / 'venv').resolve(), target_is_directory=True)
    src_deps, dst_deps = BASE / 'dependencies', ROOT / 'dependencies'
    (dst_deps / 'official/tasks').mkdir(parents=True)
    specs = {t['name']: t for t in read(BASE / 'tasks.json')['tasks']}
    for task in TASKS:
        shutil.copytree(src_deps / 'official/tasks' / task, dst_deps / 'official/tasks' / task)
        cache = ROOT / 'dependency-cache' / task
        shutil.copytree(BASE / 'dependency-cache' / task, cache)
        check(file_hash(cache / 'dependencies.tar') == read(cache / 'ready.json')['archive_sha256'], 'Cache drift')
    shutil.copy2(src_deps / 'network_proxy.py', dst_deps / 'network_proxy.py')
    deps = {p.relative_to(dst_deps).as_posix(): file_hash(p) for p in dst_deps.rglob('*') if p.is_file()}
    old_deps = read(src_deps / 'ready.json')['files']
    expected_deps = {n: v for n, v in old_deps.items()
                     if n == 'network_proxy.py' or any(n.startswith('official/tasks/' + t + '/') for t in TASKS)}
    check(deps == expected_deps, 'Official tasks/verifier differ from prior seal')
    save(dst_deps / 'ready.json', dict(files=deps))
    save(ROOT / 'tasks.json', dict(benchmark='Terminal-Bench 2.0', commit=COMMIT, population=89, tasks=[specs[n] for n in TASKS]))
    # Keep both established capacity lanes. Both Harbor aliases below instantiate the same candidate.
    rows = [dict(task=n, arm=lane, stage='first', job='tb2-v7-recovery-' + n, state='pending')
            for n, lane in zip(TASKS, ('hld-old','hld-new'))]
    save(ROOT / 'claimed-pending.json', dict(rows=rows))
    save(ROOT / 'historical-control.json', history)
    save(ROOT / 'experiment.json', OPTS)
    profile.update(campaign_limit_microcny=40_000_000, jobs=[r['job'] for r in rows])
    save(ROOT / 'budget-profile.json', profile)
    protocol.update(arms=[CANDIDATE], selection=list(TASKS), total_trials=2, max_trials_with_retry=2, paired_tasks=2,
                    source_by_arm={r['arm']: CANDIDATE + ' using hld-old policy' for r in rows},
                    concurrency={'total':2,'per_scheduling_lane':1,'per_method':2},
                    comparison='Two diagnostic tasks versus prior frozen V7 official scores', experiment=OPTS,
                    historical_exposure='Historical terminal traces from both tasks informed the recovery change.')
    protocol['budget'].update(campaign_cny=40, per_run_cny=20, server_solver_seconds=7200, shared_requests=400, shared_tools=600)
    save(ROOT / 'protocol.json', protocol)
    (ROOT / 'experiment.py').write_text("""import json
def validate_protocol(root):
    from pathlib import Path
    r=lambda n: json.loads((root/n).read_text())
    assert r('experiment.json')==r('protocol.json')['experiment']==EXPECTED
    assert [x['name'] for x in r('tasks.json')['tasks']]==TASKS
    assert [(x['task'],x['arm'],x['stage']) for x in r('claimed-pending.json')['rows']]==list(zip(TASKS,('hld-old','hld-new'),('first','first')))
""" + f'EXPECTED={OPTS!r}\nTASKS={list(TASKS)!r}\n')
    campaign = ROOT / 'campaign.py'
    body = campaign.read_text()
    proxy = re.findall(r'(?m)^PORT=(\d+)$', body)
    budget = re.findall(r'BudgetService\(ROOT,port=(\d+)\)', body)
    check(len(proxy) == len(budget) == 1, 'Unknown campaign port assignments')
    with socket.socket() as p, socket.socket() as b:
        p.bind(('0.0.0.0', 0))
        b.bind(('0.0.0.0', 0))
        body = rewrite_once(body, 'PORT=' + proxy[0], f'PORT={p.getsockname()[1]}')
        body = rewrite_once(body, 'BudgetService(ROOT,port=' + budget[0] + ')',
                            f'BudgetService(ROOT,port={b.getsockname()[1]})')
    body = rewrite_once(body, 'total_trials=10', 'total_trials=2')
    check(all(s in body for s in ("env.update(ENTRY_ACCEPTANCE='1')", 'if len(active)>=2:break',
              'return choose(rows, active_arms, external_rows())', 'if not space_ready(row')), 'Campaign admission drift')
    campaign.write_text(body)
    agents = ROOT / 'agents.py'
    agent_code = rewrite_once(agents.read_text(), 'hld-v7-frozen-control', 'hld-v7-outcome-recovery')
    agents.write_text(agent_code + '\n# Both scheduler lanes load exactly the frozen-policy candidate.\nRecuris=HLD\nOfflineRecuris=OfflineHLD\n')
    probe = ROOT / 'entry_probe.py'
    text = probe.read_text()
    line = re.search(r'(?m)^( +)assert ledger\.status\(\).*?$', text)
    check(line is not None, 'Unrecognized keyless probe')
    indent = line[1]
    proof = "\n".join(indent + s for s in [
        "proof=await agent.exec_as_root(environment,'cat /logs/agent/live/loaded-candidate.json',timeout_sec=15)",
        "lock=json.loads((root/'algorithm-source-lock.json').read_text())", 
        "assert proof.return_code==0 and json.loads(proof.stdout)['loaded']=={n:lock['sources'][n] for n in ('plugin.mjs','full-task.mjs','outcome-recovery.mjs')}"])
    probe.write_text(text[:line.start()] + proof + '\n' + text[line.start():])
    build_runtime(data)
    seal = {p.name: file_hash(p) for p in ROOT.iterdir() if p.is_file()}
    save(ROOT / 'ready.json', dict(passed=True, files=seal))


def remote(mode):
    global ROOT
    check(socket.gethostname() == 'BC-Server01', 'Wrong host for reference campaign')
    data = json.load(sys.stdin)
    if mode == 'prepare':
        import fcntl
        target = ROOT
        with target.with_suffix('.prepare.lock').open('a') as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            if not target.exists():
                with tempfile.TemporaryDirectory(dir=target.parent, prefix='.' + target.name + '-') as staging:
                    try:
                        ROOT = Path(staging) / 'assembled'
                        prepare(data)
                        subprocess.run([str(ROOT / 'venv/bin/python'), str(ROOT / 'campaign.py')], cwd=ROOT, check=True)
                        ROOT.rename(target)
                    finally:
                        ROOT = target
        check(read(ROOT / 'algorithm-source-lock.json')['sources'] == data['hashes'], 'Existing campaign source mismatch')
        command = [str(ROOT / 'venv/bin/python'), str(ROOT / 'campaign.py')]
        subprocess.run(command, cwd=ROOT, check=True)
        print(json.dumps(dict(ready=True, root=str(ROOT), calls=0)))
    else:
        check(mode == 'launch', 'Unknown remote command')
        check(read(ROOT / 'algorithm-source-lock.json')['sources'] == data['hashes'], 'Remote source drift before launch')
        subprocess.run([str(ROOT / 'venv/bin/python'), str(ROOT / 'campaign.py'), '--launch'], cwd=ROOT,
                       input=json.dumps({'key': data['key']}), text=True, check=True)


def ssh(mode, payload):
    code = base64.b64encode(Path(__file__).read_bytes()).decode('ascii')
    remote_cmd = f"""python3 -c "import base64;exec(compile(base64.b64decode('{code}'),'<pilot>','exec'))" --remote-{mode}"""
    argv = ['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','StrictHostKeyChecking=yes',
            '-i', str(Path.home()/'.ssh/cubestudio_notebook'), 'lizh639@172.16.108.236', remote_cmd]
    subprocess.run(argv, input=json.dumps(payload), text=True, check=True, timeout=900 if mode=='prepare' else 90)


def main():
    if sys.argv[1:] in (['--remote-prepare'], ['--remote-launch']):
        return remote(sys.argv[1].removeprefix('--remote-'))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start', action='store_true', help='Prepare the isolated campaign, then launch its two one-shot tasks.')
    parser.add_argument('--paid-receipt', type=Path,
                        default=Path(__file__).with_name('paired-local-paid') / 'complete-summary.json')
    args = parser.parse_args()
    data = local_bundle()
    check_loader()
    receipt = read(args.paid_receipt)
    check(receipt['model'] == PROFILE['model'] and receipt['recovery_sha256'] == data['hashes']['outcome-recovery.mjs']
          and receipt['unknown'] == 0 and any(a['arm']=='new' and a['passed'] is True and a['native_actions'] > 0
          for a in receipt['arms']), 'Paid functional acceptance missing or failed')
    print(json.dumps(dict(tasks=TASKS, profile=PROFILE, limits=OPTS, comparison=data['history'],
                          sources={n:data['hashes'][n] for n in sorted(REQUIRED)}, root=ROOT.as_posix(),
                          esm_loader_checked=True, paid_receipt_sha256=file_hash(args.paid_receipt),
                          fullContextChars=24000, memoryReserveChars=8000, remote_connections=0), indent=2), flush=True)
    if not args.start:
        return
    ssh('prepare', data)
    key = (Path(__file__).resolve().parents[2] / '.runtime-secrets/taotoken-evolution-20261123.key').read_text().strip()
    check(key, 'Missing campaign credential')
    ssh('launch', dict(key=key, hashes=data['hashes']))


if __name__ == '__main__':
    main()
