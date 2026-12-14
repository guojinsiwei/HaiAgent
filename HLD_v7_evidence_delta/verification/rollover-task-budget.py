"""Start a fresh 50-CNY queue after the native supervisor drains its admitted work."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import time


CAP = 50_000_000


def read(path):
    return json.loads(path.read_bytes())


def put(path, data):
    tmp = path.with_name(path.name + '.new')
    tmp.write_bytes(data)
    os.replace(tmp, path)


def write(path, value):
    put(path, (json.dumps(value, indent=2) + '\n').encode())


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(2**20), b''):
            h.update(block)
    return h.hexdigest()


def wait_for_source(src):
    health = read(src / 'health.json')
    if health['state'] in ('running', 'starting', 'draining', 'held_low_disk'):
        sys.path.insert(0, str(src))
        from recovery import owned_alive
        if not owned_alive(health['supervisor_identity']):
            raise RuntimeError('Stale source supervisor')
        control = src / 'control.json'
        request = dict(command='drain', supervisor_identity=health['supervisor_identity'])
        if control.exists() and read(control).get('command') != 'drain':
            raise RuntimeError('Existing control directive')
        write(control, request)
        while health['state'] not in ('drained', 'finished'):
            time.sleep(8)
            health = read(src / 'health.json')
            if health['state'] not in ('drained', 'finished') and not owned_alive(request['supervisor_identity']):
                raise RuntimeError('Supervisor exited without final checkpoint')
    if health['state'] not in ('finished', 'drained') or health['active']:
        raise RuntimeError('Source not drained')
    return health


def new_queue(health):
    rows = []
    provenance = {}
    for original in health['rows']:
        result = original.get('result') or {}
        stop = (result.get('budget_stop') or {}).get('reason')
        provider = (result.get('provider') or {}).get('reason')
        capped = 'per_task_budget_exhausted' in (stop, provider)
        if original['state'] != 'pending' and not (capped and result.get('reward') != 1):
            continue
        job = original['job'] + '-b50'
        rows.append(dict(task=original['task'], arm=original['arm'], state='pending', stage='first', job=job))
        provenance[job] = dict(previous_job=original['job'], previous_attempt=original.get('attempt_id'),
                               reason='20_cny_stop' if capped else 'unstarted', reward=result.get('reward'))
    return rows, provenance


def set_runtime_cap(data):
    for old, new in [(b'limitCny: 20', b'limitCny: 50'), (b'per_task_cny:20', b'per_task_cny:50'),
                     (b'estimatePeakCny:20', b'estimatePeakCny:50')]:
        data = data.replace(old, new)
    return data


def stage(src, dst, health, rows, provenance):
    pins = read(src / 'ready.json')['files']
    for name, expected in pins.items():
        source = src / name
        target = dst / name
        if digest(source) != expected:
            raise RuntimeError('Source drift: ' + name)
        target.parent.mkdir(exist_ok=True, parents=True)
        if not target.exists():
            os.link(source, target)
    for name in ('venv', 'dependencies', 'dependency-cache', 'image-cache', 'incoming', 'smoke'):
        source, target = src / name, dst / name
        if source.exists() and not target.exists():
            target.symlink_to(source.resolve(), target_is_directory=True)
    names = list(dict.fromkeys(r['task'] for r in rows))
    for dirname in ('image-admissions', 'environment-locks'):
        folder = dst / dirname
        folder.mkdir(exist_ok=True)
        for task in names:
            original = src / dirname / (task + '.json')
            if original.exists():
                shutil.copyfile(original, folder / original.name)
            elif dirname == 'image-admissions':
                raise RuntimeError('Missing original image admission for ' + task)
    budget = read(src / 'budget-profile.json')
    assert budget['task_limit_microcny'] == 20_000_000
    assert [budget[k] for k in ('solver_seconds','requests_per_task','tools_per_task','max_output_tokens')] == [7200,400,600,16384]
    # The closed queue's unresolved reservations remain charged to its allocation.
    remaining = health['spending']['remaining_microcny']
    batch_limit = min(CAP * len(rows), remaining)
    assert batch_limit > 0 and not health['spending'].get('halt_reason')
    budget.update(task_limit_microcny=CAP, campaign_limit_microcny=batch_limit, jobs=[r['job'] for r in rows])
    exp = dict(read(src / 'experiment.json'), task_count=len(names), trial_count=len(rows),
               per_run_cny=50, campaign_cny=batch_limit / 1e6)
    proto = read(src / 'protocol.json')
    proto['budget'].update(per_run_cny=50, campaign_cny=exp['campaign_cny'])
    proto.update(experiment=exp, selection=names, total_trials=len(rows), max_trials_with_retry=len(rows))
    tasks = read(src / 'tasks.json')
    by_name = {t['name']: t for t in tasks['tasks']}
    tasks['tasks'] = [by_name[n] for n in names]
    for name, data in [('budget-profile.json', budget), ('protocol.json', proto), ('experiment.json', exp),
                       ('tasks.json', tasks), ('claimed-pending.json', dict(rows=rows))]:
        write(dst / name, data)
    validation = ("import json\ndef validate_protocol(root):\n"
                  "    read=lambda n: json.loads((root/n).read_bytes())\n"
                  f"    assert read('protocol.json')['experiment']==read('experiment.json')=={exp!r}\n"
                  f"    assert read('claimed-pending.json')['rows']=={rows!r}\n"
                  f"    assert [x['name'] for x in read('tasks.json')['tasks']]=={names!r}\n"
                  f"    assert read('budget-profile.json')['task_limit_microcny']=={CAP}\n")
    put(dst / 'experiment.py', validation.encode())
    camp = (src / 'campaign.py').read_text()
    old_first = 'tb2-rcgpt-surf-01-hld-new-rstan-to-pystan'
    if "if row['job'] != " + repr(old_first) in camp:
        camp = camp.replace(old_first, rows[0]['job'])
    camp = re.sub(r'total_trials=\d+,retry_batches=0', f'total_trials={len(rows)},retry_batches=0', camp)
    put(dst / 'campaign.py', camp.encode())
    new_pins = set(pins)
    if (dst / 'gpt-overlay').exists():
        for folder in dst.glob('gpt-overlay*'):
            for p in folder.iterdir():
                raw = (src / p.relative_to(dst)).read_bytes()
                updated = set_runtime_cap(raw)
                if updated != raw:
                    put(p, updated)
        assert b'limitCny: 50' in (dst / 'gpt-overlay/gpt-delta.patch.yml').read_bytes()
    else:
        # Overlay just the run configuration and budget receipt after the frozen tar is installed.
        for arm in ('hld-new', 'recuris'):
            relative = 'budget-overlay/' + arm
            wanted = {'kz/shared-budget.mjs', 'kz/container-run.mjs', 'kz/.runtime/hld-old.patch.yml',
                      'kz/.runtime/kz.patch.yml'}
            with tarfile.open(src / (arm + '.tar.gz'), 'r|gz') as archive:
                for member in archive:
                    if member.name not in wanted:
                        continue
                    raw = archive.extractfile(member).read()
                    name = relative + '/' + member.name[3:]
                    path = dst / name
                    path.parent.mkdir(exist_ok=True, parents=True)
                    put(path, set_runtime_cap(raw))
                    new_pins.add(name)
                    wanted.remove(member.name)
            assert not wanted
            assert b'limitCny: 50' in (dst / relative / '.runtime/hld-old.patch.yml').read_bytes()
        agent = (src / 'host_agent.py').read_text()
        anchor = '        identity=await self.exec_as_agent'
        assert agent.count(anchor)==1
        agent = agent.replace(anchor, "        overrides = ROOT/'budget-overlay'/self.source_arm\n"
                              "        for patch in sorted(p for p in overrides.rglob('*') if p.is_file()):\n"
                              "            await env.upload_file(patch, '/opt/kz/'+str(patch.relative_to(overrides)))\n"+anchor)
        put(dst / 'host_agent.py', agent.encode())
    write(dst/'budget-rollover.json', dict(source=str(src), rows=provenance, remaining_source_microcny=remaining,
                                         new_task_microcny=CAP, new_campaign_microcny=batch_limit))
    write(dst/'ready.json', dict(passed=True, files={n:digest(dst/n) for n in sorted(new_pins)}))
    subprocess.run([str(dst/'venv/bin/python'), '-B', str(dst/'campaign.py')], cwd=dst, check=True)
    write(dst/'validation.json', dict(passed=True, paid_calls=0, parent=str(src), checked_budget_profile=True))


def main():
    os.umask(0o077)
    src = Path(sys.argv[1]).resolve()
    dst = src.with_name(src.name+'-cny50')
    dst.mkdir(exist_ok=True)
    with (dst/'rollover.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        if (dst/'launch-once.marker').exists():
            return
        health = wait_for_source(src)
        rows, provenance = new_queue(health)
        if not rows:
            write(dst/'budget-rollover.json', dict(source=str(src), rows={}, new_task_microcny=CAP))
            return
        stage(src, dst, health, rows, provenance)
        subprocess.run([str(dst/'venv/bin/python'), '-B', str(dst/'dispatch.py'), 'launch'], cwd=dst, check=True)


if __name__ == '__main__':
    main()
