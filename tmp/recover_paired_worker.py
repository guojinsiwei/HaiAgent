"""One authorized recovery; credentials arrive through encrypted SSH stdin."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import urllib.request

ROOT = Path('/mnt/lizh639/BestFGS-compare-v4')
OUT = Path('/mnt/lizh639/bestfgs-runs/swe100-paired-v2')
PYTHON = '/mnt/lizh639/envs/bestfgs/bin/python'
TMUX = '/mnt/lizh639/envs/bestfgs/bin/tmux'

def main():
    data = json.load(sys.stdin)
    if os.uname().nodename != 'lizh639-aa91':
        raise RuntimeError('Wrong host')
    state = json.loads((OUT / 'raw/states/sympy__sympy-13798.json').read_text())
    if state['status'] != 'search_error' or state['model_usage']['last_failure_kind'] != 'transport' or state['attempt_count'] != 1:
        raise RuntimeError('Failure changed; inspect before retry')
    request = urllib.request.Request('https://api.deepseek.com/models', headers={'Authorization': 'Bearer ' + data['key']})
    with urllib.request.urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError('Authentication failed')
    env = dict(os.environ, DEEPSEEK_API_KEY=data['key'], PYTHONPATH=str(ROOT / 'src'), PYTHONUNBUFFERED='1',
               PYTHONDONTWRITEBYTECODE='1', OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', MPLBACKEND='Agg')
    command = [PYTHON, str(ROOT / 'run_comparison.py'), 'plan', '--plan', '/mnt/lizh639/bestfgs-runs/swe100-reserve-v2/frozen/task-plan.json',
               '--prepared-root', '/mnt/lizh639/bestfgs-runs/swe100-reserve-v2/frozen', '--output-root', str(OUT),
               '--shard-count', '2', '--shard-index', '0', '--retry-infrastructure']
    result = subprocess.run(command, env=env, cwd=ROOT, capture_output=True, text=True, timeout=90, check=True)
    if json.loads(result.stdout)['protocol_sha256'] != '8ed0e6c5e01e920a7c3b2065ae5a1e269e622578c9fc469753ffb7738f350f9d':
        raise RuntimeError('Protocol changed')
    if subprocess.run([TMUX, '-L', 'bestfgs-paired-v2', 'has-session', '-t', 'worker-0'], capture_output=True).returncode == 0:
        raise RuntimeError('Worker session already exists')
    command[2] = 'run'
    shell = 'cd ' + shlex.quote(str(ROOT)) + ' && ' + shlex.join(command) + ' >> ' + shlex.quote(str(OUT / 'worker-0.console.log')) + ' 2>&1'
    subprocess.run([TMUX, '-L', 'bestfgs-paired-v2', 'new-session', '-d', '-s', 'worker-0', shell], env=env, check=True, capture_output=True)
    print('RECOVERY_STARTED: worker-0; frozen protocol unchanged; old attempt preserved')

if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('RECOVERY_NOT_STARTED:', type(exc).__name__)
        sys.exit(2)
