"""Use only this campaign's dedicated RelayCore token; store no credentials in artifacts."""
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
SECRET = Path.home() / '.config/hld-benchmark-credentials/relaycore-dpsk-236-20261205.key'


def main():
    mode = sys.argv[1]
    assert mode in ('offline', 'smoke', 'launch')
    assert json.loads((ROOT / 'validation.json').read_text())['passed']
    env = {k: v for k, v in os.environ.items() if 'API_KEY' not in k and k not in ('NODE_OPTIONS','DSH_EXPECT_ENDPOINT')}
    secret = ''
    if mode != 'offline':
        status = SECRET.lstat()
        assert stat.S_ISREG(status.st_mode) and stat.S_IMODE(status.st_mode) == 0o600 and status.st_uid == os.getuid()
        secret = SECRET.read_text().strip()
        assert secret.startswith('sk-') and not any(c.isspace() for c in secret)
    if mode == 'launch':
        assert json.loads((ROOT/'smoke/result.json').read_text())['matchedToolResult']
        assert not (ROOT/'launch-once.marker').exists()
        proc = subprocess.run([ROOT/'venv/bin/python', ROOT/'campaign.py','--launch'],env=env,cwd=ROOT,
                              input=json.dumps({'key':secret})+'\n',text=True,capture_output=True)
        message = (proc.stdout+proc.stderr).replace(secret,'[redacted]')
        (ROOT/'launch-receipt.txt').write_text(message)
        print(message, flush=True)
        proc.check_returncode()
        return
    folder = ROOT/mode
    folder.mkdir(mode=0o700, exist_ok=(mode == 'offline'))
    with tempfile.TemporaryDirectory(dir=ROOT,prefix='probe-runtime-') as work:
        subprocess.run(['tar','-xzf',ROOT/'hld-old.tar.gz','-C',work,'kz','node'],check=True)
        cmd = [Path(work)/'node/bin/node', ROOT/'native-smoke.mjs',work,folder,mode]
        subprocess.run(cmd,env=env,cwd=work,input=secret,text=True,timeout=160,check=True)


if __name__ == '__main__':
    main()
