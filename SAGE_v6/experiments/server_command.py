"""Run an explicit Python maintenance script on the school experiment host."""
import subprocess
import shlex
import sys
from pathlib import Path


def run(code, payload=None, timeout=60):
    args = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=12', '-o',
            'IdentitiesOnly=yes', '-i', 'C:/Users/54177/.ssh/cubestudio_notebook',
            '-i', 'C:/Users/54177/.ssh/cubestudio_rsa', 'lizh639@172.16.156.27',
            'python3 -c ' + shlex.quote(code)]
    result = subprocess.run(args, input=payload, capture_output=True, text=True,
                            encoding='utf-8', timeout=timeout)
    if result.returncode:
        raise RuntimeError(result.stderr + result.stdout)
    return result.stdout


if __name__ == '__main__':
    print(run(Path(sys.argv[1]).read_text(encoding='utf-8')))
