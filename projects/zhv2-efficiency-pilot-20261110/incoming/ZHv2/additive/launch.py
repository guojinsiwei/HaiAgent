"""Deploy the frozen six-arm OSWorld cohort on the existing CPU environment."""

import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import time
import zlib

from .agent import MinimalGUIAgent
from .client import MeteredModelClient
from .config import ARMS, DEFAULT_LIMITS, validate_config
from .evolution import Registry
from .experiment import EpisodeEvaluator, run_heldout, run_training_stream
from .prepare import prepare, verify_prepared
from .runner import OSWorldEnvironment


MODEL = 'qwen3.7-flash'
BASE_URL = 'https://api.taotoken.net/v1'
SOURCE = 'https://taotoken.net/models?modelId=qwen3.7-flash'
SPLIT_COUNTS = {'train': 48, 'development': 8, 'validation': 8, 'heldout': 32}


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    staged = path.with_suffix(path.suffix + '.tmp')
    staged.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    staged.replace(path)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def freeze_cohort(old_manifest):
    old = read(old_manifest)
    training, heldout = [], []
    for domain in sorted({row['domain'] for row in old['tasks']}):
        rows = [row for row in old['tasks'] if row['domain'] == domain]
        rows.sort(key=lambda row: sha(('jz-six-qwen-v1:' + row['id']).encode()))
        if len(rows) < 10:
            raise ValueError('insufficient distinct OSWorld tasks in ' + domain)
        training.extend((row, 'train') for row in rows[:6])
        heldout.extend((row, 'heldout') for row in rows[6:10])
    pools = [(row, 'development') for row in old['local_development_pool']]
    pools += [(row, 'validation') for row in old['task_validation_pool']]
    cohort = []
    instances = set()
    for row, split in [*training, *pools, *heldout]:
        raw = Path(row['task_file']).read_bytes()
        task = json.loads(raw)
        if sha(raw) != row['task_sha256'] or task['id'] != row['id'] or task['id'] in instances:
            raise ValueError('task snapshot changed or reused across splits')
        instances.add(task['id'])
        if not Path(row['path_to_vm']).is_file():
            raise ValueError('OSWorld base VM missing')
        cohort.append({'task_id': task['id'], 'split': split, 'domain': row['domain'],
                       'instruction': task['instruction'], 'environment_task': task,
                       'path_to_vm': row['path_to_vm']})
    if Counter(row['split'] for row in cohort) != SPLIT_COUNTS:
        raise ValueError('cohort counts differ from the preregistered split')
    order = {split: index for index, split in enumerate(SPLIT_COUNTS)}
    return sorted(cohort, key=lambda row: (order[row['split']], sha(('order:' + row['task_id']).encode())))


def cpu_factory(environment, root, *, provider_sha256=None):
    from desktop_env.desktop_env import DesktopEnv
    from python.evaluation_runner import desktop_frame_stats

    provider = environment / 'desktop_env/providers/docker/provider.py'
    if sha(provider.read_bytes()) != (provider_sha256 or read(root / 'cpu-pin.json')['provider_sha256']):
        raise ValueError('CPU provider changed')

    class ReadyDesktop(OSWorldEnvironment):
        def reset(self, **kwargs):
            observation = super().reset(**kwargs)
            started = time.monotonic()
            samples, consecutive = [], 0
            while time.monotonic() - started < 180:
                if (root / 'USER-STOP.json').exists():raise RuntimeError('user_stop')
                raw = self.desktop.controller.get_screenshot()
                stats = desktop_frame_stats(raw)
                consecutive = consecutive + 1 if stats['nonblack'] else 0
                samples.append(stats)
                if consecutive >= 2 and time.monotonic() - started >= 8:
                    write(self.probe_dir / 'startup-readiness.json',
                          {'criterion':'two decoded nonblack desktop frames; animation allowed',
                           'minimum_seconds':8,'samples':samples})
                    return {**observation, 'screenshot':raw}
                time.sleep(2)
            raise TimeoutError('no decoded nonblack desktop frames')

    def create(task):
        cache = root / 'env-cache' / str(os.getpid()) / task['task_id']
        cache.mkdir(parents=True, exist_ok=True)
        desktop = DesktopEnv(provider_name='docker', path_to_vm=task['path_to_vm'],
                             cache_dir=str(cache), headless=True, screen_size=[1920, 1080],
                             recording_update='off', action_space='pyautogui',
                             require_a11y_tree=False, require_terminal=False)
        try:
            docker = desktop.provider.container
            docker.reload()
            result = ReadyDesktop(desktop, container_inspect=docker.attrs)
            result.probe_dir = cache
            return result
        except BaseException:
            desktop.close()
            raise

    create.live = True
    return create


def transport(root, budget, key):
    if not math.isfinite(budget) or budget <= 0:
        raise ValueError('explicit positive experiment budget required')
    key = key.resolve(strict=True)
    if not key.is_file() or stat.S_IMODE(key.stat().st_mode) & 0o077:
        raise ValueError('TaoToken credential must be a private server file')
    return {
        'base_url': BASE_URL, 'provider_key_file': str(key), 'budget_cny': budget,
        'shared_budget': {'path': str(root / 'budget.sqlite'), 'bucket': 'six-qwen',
                          'total_limit_cny': budget, 'bucket_limit_cny': budget},
        # Cache-write rate is the conservative ceiling used for accounting.
        'input_cny_per_million': .25, 'output_cny_per_million': .80,
        'max_input_tokens': 1_100_000, 'max_output_tokens': 6144,
        'provider_contract': {'model': MODEL, 'base_url': BASE_URL,
                              'source_url': SOURCE, 'max_context_tokens': 1_000_000},
        'request_timeout': 90, 'metadata_timeout': 20, 'transport_recoveries': 0,
        'transport_gate_directory': str(root / 'transport-gate'), 'transport_start_interval': 10,
    }


def config_for(root, arm):
    config = read(root / 'prepared' / (arm + '.json'))
    if config['model'] != MODEL:
        raise ValueError('unexpected model in frozen arm')
    return validate_config({**config, 'allow_live': True})


def blue_png():
    def chunk(kind, data):
        return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind + data))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!IIBBBBB', 128, 128, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress((b'\x00' + b'\x00\x00\xff' * 128) * 128))
            + chunk(b'IEND', b''))


def probe(root, environment, budget, key, tasks):
    out = root / 'preflight'
    out.mkdir(exist_ok=False)
    # Validate the actual CPU DesktopEnv before making a paid request.
    task = next(row for row in tasks if row['split'] == 'development')
    env = cpu_factory(environment, root)(task)
    try:
        frame = env.reset(task_config=task['environment_task'])['screenshot']
        if not isinstance(frame, bytes) or not frame:
            raise ValueError('OSWorld did not return screenshot bytes')
        (out / 'cpu-frame.png').write_bytes(frame)
    finally:
        env.close()
    cfg = config_for(root, 'baseline')
    client = MeteredModelClient(cfg, transport(root, budget, key), out / 'model')
    try:
        agent = MinimalGUIAgent(cfg, client)
        instruction = ('Identify the dominant screenshot color. If it is blue, choose the GUI '
                       'action pyautogui.click(64,64). For any other color or uncertainty return fail.')
        action = agent.next_action(instruction, blue_png())
        replies = [json.loads(line) for line in (out / 'model/model-responses.jsonl').read_text().splitlines()]
        message = replies[-1]['choices'][0]['message']
        reasoning = (replies[-1]['usage'].get('completion_tokens_details') or {}).get('reasoning_tokens', 0)
        if (action['type'] != 'gui' or len(action['codes']) != 1 or '64' not in action['codes'][0]
                or message.get('reasoning_content') or reasoning):
            raise ValueError('TaoToken image, action or disabled-thinking smoke failed')
        write(root / 'preflight.json', {'model': MODEL, 'status': 'passed',
              'calls': client.actual_requests, 'accounted_cny': client.cost,
              'prepared_sha256': sha((root / 'prepared/plan.json').read_bytes())})
    finally:
        client.close()


def arm_worker(root, environment, budget, key, tasks, arm):
    config = config_for(root, arm)
    shared = transport(root, budget, key)
    def client_factory(directory, purpose):
        return MeteredModelClient(config, shared, directory)
    client_factory.live = True
    environments = cpu_factory(environment, root)
    stop = lambda: (root / 'USER-STOP.json').exists()
    arm_root = root / 'arms' / arm
    arm_root.mkdir(parents=True, exist_ok=False)
    splits = {split: [task for task in tasks if task['split'] == split] for split in SPLIT_COUNTS}
    evaluator = None
    if config['features']['task_memory']:
        evaluator = EpisodeEvaluator(config, splits['development'] + splits['validation'], arm_root / 'evaluation',
                                     client_factory, environments, stop_requested=stop)
    report = run_training_stream(config, splits['train'], arm_root / 'train',
                                 client_factory, environments, evaluator=evaluator, stop_requested=stop)
    if report['status'] == 'completed' and not stop():
        registry = Registry(arm_root / 'train/registry', config)
        run_heldout(config, splits['heldout'], arm_root / 'heldout', client_factory, environments,
                    registry=registry, stop_requested=stop)
    return report['status'] in ('completed', 'paused')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('prepare', 'probe', 'launch', 'arm'))
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--environment', type=Path, required=True)
    parser.add_argument('--old-manifest', type=Path)
    parser.add_argument('--budget', type=float)
    parser.add_argument('--key-file', type=Path)
    parser.add_argument('--arm', choices=ARMS)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    environment = args.environment.resolve(strict=True)
    sys.path[:0] = [str(environment), str(Path(__file__).resolve().parents[1] / 'yz_source')]
    provider = environment / 'desktop_env/providers/docker/provider.py'
    if args.mode == 'prepare':
        tasks = freeze_cohort(args.old_manifest)
        prepare(root / 'prepared', MODEL, tasks=tasks, limits={**DEFAULT_LIMITS, 'max_seconds': 7200})
        verify_prepared(root / 'prepared')
        write(root / 'cpu-pin.json', {'provider_sha256': sha(provider.read_bytes()), 'environment': str(environment)})
        gate = root / 'transport-gate'
        gate.mkdir()
        write(gate / 'health.json', {})
        write(gate / 'settings.json', {'max_inflight': 2})
        for index in range(2):
            (gate / f'slot-{index}.lock').touch(exist_ok=False)
        print(json.dumps({'model': MODEL, 'arms': list(ARMS), 'splits': SPLIT_COUNTS}))
        return
    if args.budget is None or args.key_file is None:
        parser.error('launch requires the authorized budget and server credential file')
    if (root / 'USER-STOP.json').exists():
        raise ValueError('run was explicitly stopped')
    plan = verify_prepared(root / 'prepared')
    tasks = plan['tasks']
    transport(root, args.budget, args.key_file)
    if args.mode == 'probe':
        probe(root, environment, args.budget, args.key_file, tasks)
        return
    receipt = read(root / 'preflight.json')
    if receipt['prepared_sha256'] != sha((root / 'prepared/plan.json').read_bytes()):
        raise ValueError('preflight was for another frozen plan')
    if args.mode == 'arm':
        sys.exit(0 if arm_worker(root, environment, args.budget, args.key_file, tasks, args.arm) else 2)
    with (root / 'launch.lock').open('x'):
        pass
    workers = {}
    for arm in ARMS:
        command = [sys.executable, '-m', 'additive.launch', 'arm', '--root', str(root),
                   '--environment', str(environment), '--budget', str(args.budget),
                   '--key-file', str(args.key_file), '--arm', arm]
        with (root / (arm + '.log')).open('x', encoding='utf-8') as log:
            workers[arm] = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
    write(root / 'launch.json', {'pid': os.getpid(), 'model': MODEL, 'budget_cny': args.budget,
                                 'workers': {arm: proc.pid for arm, proc in workers.items()}})
    write(root / 'exit.json', {arm: proc.wait() for arm, proc in workers.items()})


if __name__ == '__main__':
    main()
