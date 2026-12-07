"""Resume drained arms; retry only proven pre-agent VM boot failures."""
import concurrent.futures
import fcntl
import json
import os
from pathlib import Path
import sys
import time
import uuid

ROOT = Path('/data/share/lizh639/jz-live-validation-20261104/osworld-cpu-200-20261106')
ARMS = ('full', 'without_local', 'without_task', 'without_collaboration')


def safe_boot_failure(out):
    log = out.with_suffix('.log')
    if not out.is_dir() or not log.exists():
        return False
    # DesktopEnv construction precedes SUZAgent and task reset. Require its
    # exact failure plus an exhaustive artifact allowlist, not just no result.
    names = {str(p.relative_to(out)) for p in out.rglob('*')}
    text = log.read_text(errors='replace')
    return (names == {'run-config.json', 'task.json'}
            and 'desktop=DesktopEnv(' in text
            and 'TimeoutError: VM failed to become ready within timeout period' in text)


def archive_boot(out):
    if not safe_boot_failure(out):
        raise ValueError('attempt is not a proven pre-agent boot failure')
    archive = out.parent / 'boot-recovery' / (out.name + '-' + uuid.uuid4().hex)
    archive.parent.mkdir(exist_ok=True)
    out.rename(archive)
    out.with_suffix('.log').rename(archive / 'worker.log')
    (archive / 'recovery.json').write_text(json.dumps({
        'reason': 'VM constructor timeout before agent construction',
        'scored': False, 'time': time.time()}))


def arm_workers(arm):
    marker = str(ROOT / 'arms' / arm / 'episodes') + '/'
    for path in Path('/proc').glob('[0-9]*/cmdline'):
        try:
            args = path.read_bytes().decode(errors='replace').split('\0')
            if 'worker' in args and any(x.startswith(marker) for x in args):
                return True
        except OSError:
            pass
    return False


def main():
    sys.path.insert(0, str(ROOT))
    import stream_runner
    native = stream_runner.load_native(ROOT)
    plan, manifest = native.read(ROOT / 'plan.json'), native.read(ROOT / 'manifest.json')
    native.check_stop(ROOT)
    assert native.cli(plan, 'lock')['sha256'] == plan['runtime_sha256']
    assert native.sha(manifest) == plan['manifest_sha256']
    assert native.sha(native.read(ROOT / 'base-config.json')) == plan['base_config_sha256']
    sys.path[:0] = [str(Path(plan['assets']) / 'deps'), plan['osworld']]
    native.original_base_config = native.base_config
    native.base_config = lambda *a, **kw: dict(native.original_base_config(*a, **kw),
        transport_recoveries=1, bounded_response_recovery=True)
    original_episode = native.episode

    def episode(root, plan, arm, job, current, out):
        for attempt in range(2):
            try:
                return original_episode(root, plan, arm, job, current, out)
            except Exception:
                if attempt or not safe_boot_failure(out):
                    raise
                native.check_stop(root)
                archive_boot(out)
    native.episode = episode

    def resume(arm):
        with (ROOT / 'arms' / arm / 'recovery.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            native.check_stop(ROOT)
            if arm_workers(arm):
                raise RuntimeError('arm still has a live task')
            state = native.read(ROOT / 'arms' / arm / 'status.json')
            assert state['status'] == 'stopped'
            native.save(ROOT / 'arms' / arm / 'before-boot-recovery.json', state)
            done = {x['index'] for x in state['results']}
            for out in (ROOT / 'arms' / arm / 'episodes').glob('[0-9][0-9][0-9]'):
                if int(out.name) not in done and safe_boot_failure(out):
                    archive_boot(out)
            return stream_runner.run_arm(native, ROOT, plan, manifest, arm, True)

    with (ROOT / 'boot-recovery.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        native.save(ROOT / 'boot-recovery-launch.json', {'pid': os.getpid(), 'time': time.time(),
            'runtime_sha256': plan['runtime_sha256'], 'workers_per_arm': 2, 'gpu': False})
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            pending, submitted = {}, set()
            while len(submitted) < 4 or pending:
                native.check_stop(ROOT)
                for arm in ARMS:
                    if arm in submitted:
                        continue
                    state = native.read(ROOT / 'arms' / arm / 'status.json')
                    if (arm in ('without_local', 'without_task')
                            and state['status'] == 'running' and not arm_workers(arm)
                            and (ROOT / 'arms' / arm / 'before-boot-recovery.json').exists()):
                        state.update(status='stopped', error='recovery parent replaced after configuration adoption fix')
                        native.save(ROOT / 'arms' / arm / 'status.json', state)
                    if state['status'] == 'completed':
                        submitted.add(arm)
                    elif state['status'] == 'stopped' and not arm_workers(arm):
                        submitted.add(arm)
                        pending[pool.submit(resume, arm)] = arm
                for future in list(pending):
                    if future.done():
                        arm = pending.pop(future)
                        try:
                            result = future.result()
                        except Exception as error:
                            result = {'arm': arm, 'error': str(error)}
                        native.save(ROOT / 'arms' / arm / 'boot-recovery-result.json', result)
                time.sleep(5)


if __name__ == '__main__':
    main()

