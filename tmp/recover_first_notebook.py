import json
import subprocess
import sys

def main():
    base = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15', 'cubestudio_container']
    result = subprocess.run(base + ['/mnt/lizh639/envs/bestfgs/bin/tmux show-environment -g DEEPSEEK_API_KEY'], capture_output=True, text=True, check=True, timeout=30)
    if not result.stdout.startswith('DEEPSEEK_API_KEY='):
        raise RuntimeError('Missing credential')
    key = result.stdout.strip().split('=', 1)[1]
    result = subprocess.run(base + ['/mnt/lizh639/envs/bestfgs/bin/python /mnt/lizh639/notebook-tools/recover_paired_worker.py'],
                            input=json.dumps({'key': key}), text=True, capture_output=True, timeout=150)
    print(result.stdout)
    return result.returncode

if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        print('RECOVERY_CHECK_FAILED', type(exc).__name__)
        sys.exit(2)
