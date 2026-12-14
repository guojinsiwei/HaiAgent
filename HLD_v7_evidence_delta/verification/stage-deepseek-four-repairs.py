"""Create a fresh DeepSeek campaign containing only the authorized reruns."""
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
    temporary = path.with_suffix(path.suffix + '.next')
    temporary.write_text(text, encoding='utf-8')
    temporary.replace(path)


def write(path, obj):
    put(path, json.dumps(obj, indent=2) + '\n')


def edit(path, old, new):
    body = path.read_text()
    if body.count(old) != 1:
        raise ValueError(f'Expected one edit anchor in {path.name}: {old}')
    put(path, body.replace(old, new))


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def unpack_members(bundle, names):
    contents = {}
    with tarfile.open(bundle, 'r|gz') as archive:
        for member in archive:
            if member.name in names:
                contents[member.name] = archive.extractfile(member).read()
                if len(contents) == len(names):
                    return contents
    raise ValueError(f'Missing runtime members: {names - contents.keys()}')


def chess_guard(root, local):
    name = 'kz/provider-guard.mjs'
    members = unpack_members(root / 'recuris.tar.gz', {name, 'kz/messages-protocol.mjs', 'kz/relay-recovery.mjs',
                            'kz/spending-client.mjs', 'node/bin/node'})
    overlay = root / 'repair-overlay'
    overlay.mkdir()
    guard = overlay / 'provider-guard.mjs'
    put(guard, members[name].decode())
    edit(guard, '    let checkpoint=checkpointRequest(directory,requestInit.body);',
         '    let zeroToolRecoveryUsed=false;\n    let checkpoint=checkpointRequest(directory,requestInit.body);')
    anchor = "      if(totalUsage(usage)===null)return fail('accounting','usage_unavailable');"
    edit(guard, anchor, anchor + '''
      if (response.status===200 && sse && !streamError && !JSON.parse(requestInit.body).tools?.length &&
          events.some(event => event.type==='message_delta' && event.delta?.stop_reason==='tool_use')) {
        const body=JSON.parse(requestInit.body);
        const last=body.messages?.at(-1);
        if(zeroToolRecoveryUsed || attempt+1>=maxAttempts || init?.signal?.aborted || last?.role!=='user' ||
            !(typeof last.content==='string' || Array.isArray(last.content))) {
          return fail('protocol','unexpected_tool_stop_without_tools');
        }
        const hint={type:'text',text:'No tools are available for this request. Return the requested result as text in its original format.'};
        last.content=Array.isArray(last.content) ? [...last.content,hint] : [{type:'text',text:last.content},hint];
        requestInit={...requestInit,body:JSON.stringify(body)};
        checkpoint=checkpointRequest(directory,requestInit.body);
        zeroToolRecoveryUsed=true;
        record({event:'zero_tool_stop_recovery',lease,checkpoint_id:checkpoint.id,tools_delivered:0});
        continue;
      }''')
    # Test the real guard and its real parsing/settlement helpers locally.
    tests = root / 'offline-repair-check'
    tests.mkdir()
    node = tests / 'node'
    node.write_bytes(members['node/bin/node'])
    node.chmod(0o700)
    shutil.copyfile(guard, tests / guard.name)
    for dependency in ('messages-protocol.mjs', 'relay-recovery.mjs', 'spending-client.mjs'):
        (tests / dependency).write_bytes(members[f'kz/{dependency}'])
    test_file = tests / 'deepseek-zero-tool.test.mjs'
    shutil.copyfile(local / test_file.name, test_file)
    result = subprocess.run([node, '--test', test_file], check=True, capture_output=True, text=True, timeout=30)
    put(root / 'OFFLINE-REPAIR-VERIFY.log', result.stdout)
    host = root / 'host_agent.py'
    anchor = "        identity=await self.exec_as_agent(env,'id -u; id -g; pwd',timeout_sec=30)"
    edit(host, anchor, '''        if os.environ.get('PAIRED_TASK')=='chess-best-move':
            await env.upload_file(ROOT/'repair-overlay/provider-guard.mjs','/opt/kz/provider-guard.mjs')
''' + anchor)
    return str(guard.relative_to(root))


def stage(source, root, other=None):
    local = Path(__file__).resolve().parent
    caffe = other is None
    primary = read(source / 'protocol.json')
    budget = read(source / 'budget-profile.json')
    assert (primary['model'], primary['endpoint']) == ('deepseek-flash', 'https://api.relaycore.cn/v1/messages')
    assert primary['candidate_source_tree'].startswith('5e342ae55aae')
    caps = ('solver_seconds', 'requests_per_task', 'tools_per_task', 'task_limit_microcny', 'max_output_tokens')
    assert tuple(budget[k] for k in caps) == (7200, 400, 600, 20_000_000, 16384)
    seal = read(source / 'ready.json')
    assert seal['passed']
    selected = {'caffe-cifar-10': ('recuris', source)} if caffe else {
        'make-mips-interpreter': ('hld-new', other),
        'mailman': ('hld-new', other),
        'chess-best-move': ('recuris', source),
    }
    if other:
        assert read(other / 'protocol.json')['candidate_source_tree'] == primary['candidate_source_tree']
    root.mkdir(mode=0o700)
    for name, expected in seal['files'].items():
        old = source / name
        assert digest(old) == expected, name
        os.link(old, root / name)
    (root / 'venv').symlink_to((source / 'venv').resolve(), target_is_directory=True)
    shutil.copytree(source / 'smoke', root / 'smoke')
    for folder in ('image-admissions', 'environment-locks', 'dependency-cache', 'image-cache'):
        (root / folder).mkdir()
    dependencies = root / 'dependencies'
    (dependencies / 'official/tasks').mkdir(parents=True)
    for entry in (source / 'dependencies').iterdir():
        if entry.name not in ('official', 'ready.json'):
            (dependencies / entry.name).symlink_to(entry.resolve(), target_is_directory=entry.is_dir())
    for entry in (source / 'dependencies/official').iterdir():
        if entry.name != 'tasks':
            (dependencies / 'official' / entry.name).symlink_to(entry.resolve(), target_is_directory=entry.is_dir())

    dep_seal = read(source / 'dependencies/ready.json')
    dep_pins = {name: value for name, value in dep_seal['files'].items() if not name.startswith('official/tasks/')}
    rows, tasks, disk, images, provenance = [], [], {}, {}, {}
    for i, (task, (arm, original)) in enumerate(selected.items(), 1):
        job = f'tb2-dsfresh-{i:02d}-{arm}-{task}'
        rows.append(dict(task=task, arm=arm, stage='first', job=job, state='pending'))
        tasks.append(next(row for row in read(original / 'tasks.json')['tasks'] if row['name'] == task))
        disk[task] = read(original / 'disk-reservations.json')[task]
        (dependencies / 'official/tasks' / task).symlink_to((original/'dependencies/official/tasks'/task).resolve(strict=True),
                                                           target_is_directory=True)
        task_pins = {name: value for name, value in read(original / 'dependencies/ready.json')['files'].items()
                     if name.startswith(f'official/tasks/{task}/')}
        assert f'official/tasks/{task}/instruction.md' in task_pins
        dep_pins.update(task_pins)
        for folder in ('image-admissions', 'environment-locks'):
            file = original / folder / f'{task}.json'
            shutil.copyfile(file, root / folder / file.name)
        for folder in ('dependency-cache', 'image-cache'):
            cache = original / folder / task
            if cache.exists():
                (root / folder / task).symlink_to(cache.resolve(), target_is_directory=True)
        image_file = original / 'migration-original-images.json'
        if image_file.exists():
            images[task] = read(image_file)[task]
        h = read(original / 'health.json')
        previous = next(row for row in h['rows'] if row['task'] == task and row['arm'] == arm)
        assert previous.get('attempt_id'), task
        provenance[task] = dict(root=str(original), original_job=previous['job'], original_attempt=previous['attempt_id'])
    write(dependencies / 'ready.json', dict(dep_seal, files=dep_pins))

    experiment = read(source / 'experiment.json')
    experiment.update(task_count=len(rows), trial_count=len(rows), campaign_cny=20 * len(rows))
    budget.update(campaign_limit_microcny=20_000_000 * len(rows), jobs=[row['job'] for row in rows])
    primary['budget']['campaign_cny'] = 20 * len(rows)
    primary.update(experiment=experiment, selection=list(selected), total_trials=len(rows), max_trials_with_retry=len(rows),
                   model_request_concurrency=1, operator_fresh_reruns=provenance)
    files = {'tasks.json': dict(read(source / 'tasks.json'), tasks=tasks), 'claimed-pending.json': dict(rows=rows),
             'disk-reservations.json': disk, 'budget-profile.json': budget, 'protocol.json': primary,
             'experiment.json': experiment, 'original-failures.json': provenance}
    if images:
        files['migration-original-images.json'] = images
    if (root / 'migration-handoff.json').exists():
        files['migration-handoff.json'] = dict(partition='surf', rows=rows)
    for name, data in files.items():
        write(root / name, data)
    put(root / 'experiment.py', f'''import json

def validate_protocol(root):
    def read(name):
        return json.loads((root / name).read_bytes())
    assert read('experiment.json') == read('protocol.json')['experiment'] == {experiment!r}
    assert [task['name'] for task in read('tasks.json')['tasks']] == {list(selected)!r}
    assert read('claimed-pending.json')['rows'] == {rows!r}
''')
    campaign = root / 'campaign.py'
    extra = {'original-failures.json'}
    if caffe:
        extra.add('caffe_watchdog.py')
        shutil.copyfile(local / 'deepseek-caffe-watchdog.py', root / 'caffe_watchdog.py')
        host = root / 'host_agent.py'
        edit(host, "        result=await env._run_docker_compose_command(command+['main','/opt/node/bin/node','/opt/kz/container-run.mjs'],\n"
                   '            stdin_data=json.dumps(payload).encode(),check=False,timeout_sec=None)',
             "        from caffe_watchdog import solver_watchdog\n"
             "        deadline_receipt=self.logs_dir/'host-solver-deadline.json'\n"
             "        with solver_watchdog(env,deadline_receipt):\n"
             "            result=await env._run_docker_compose_command(command+['main','/opt/node/bin/node','/opt/kz/container-run.mjs'],\n"
             "                stdin_data=json.dumps(payload).encode(),check=False,timeout_sec=7250)\n"
             "        if deadline_receipt.exists():raise RuntimeError('Caffe solver required host-side timeout cleanup')")
        edit(campaign, 'port=55930', 'port=55932')
        edit(campaign, 'network_proxy.ThreadingHTTPServer((network_proxy.HOST,PORT),network_proxy.Handler)',
             'network_proxy.ThreadingHTTPServer((network_proxy.HOST,0),network_proxy.Handler)')
        edit(campaign, ':{PORT}', ':{proxy.server_address[1]}')
    else:
        extra.add(chess_guard(root, local))
        lifecycle = other / 'lifecycle_guard.py'
        assert digest(lifecycle) == read(other / 'ready.json')['files']['lifecycle_guard.py']
        assert "task_dir.name=='mailman'" in lifecycle.read_text()
        put(root / 'lifecycle_guard.py', lifecycle.read_text())
        edit(campaign, 'port=55923', 'port=55928')
        edit(campaign, 'total_trials=13,retry_batches=0', 'total_trials=3,retry_batches=0')
        # Do not spend a solver's clock waiting behind another paid solver.
        anchor = "                        if row.get('preflight_ok') and supplement_request_cap()<1:"
        edit(campaign, anchor, "                        if row.get('preflight_ok') and any(not run['offline'] for run in active.values()):\n"
             "                            continue\n" + anchor)
        # Preserve the node's original dynamic capacity gate, with a dedicated one-request ledger for this campaign.
        path = root / 'spending.py'
        edit(path, '>= supplement_request_cap():', '>= 1:')
        edit(path, 'from supplement_capacity import supplement_request_cap\n', '')
        anchor = "        local_stop=native_limit(live,exit_valid,ex,usage,read(ROOT/'budget-profile.json')) or {}"
        edit(campaign, anchor, anchor + "\n    if local_stop.get('reason')=='budget_wait_aborted' and not out['budget_exhausted']:\n"
             "        out['engineering_clean']=False")
    names = set(seal['files']) | extra
    write(root / 'ready.json', dict(passed=True, files={name: digest(root / name) for name in sorted(names)}))
    for name in ('campaign.py', 'host_agent.py', 'spending.py', 'lifecycle_guard.py'):
        compile((root / name).read_bytes(), name, 'exec')
    subprocess.run([root / 'venv/bin/python', '-B', root / 'campaign.py'], cwd=root, check=True, timeout=180)
    write(root / 'validation.json', dict(passed=True, paid_calls=0, attempt='fresh_only', previous=provenance))


if __name__ == '__main__':
    stage(*[Path(value).resolve() for value in sys.argv[1:]])
