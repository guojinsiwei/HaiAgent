"""Read-only SSH resource audit. Run from stdin; never changes server state."""
import collections
import datetime
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import urllib.parse


class Docker(http.client.HTTPConnection):
    def __init__(self):
        super().__init__('localhost', timeout=480)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect('/var/run/docker.sock')


def api(path, timeout=480):
    c = Docker()
    c.timeout = timeout
    c.request('GET', path)
    r = c.getresponse()
    data = r.read()
    if r.status != 200:
        raise RuntimeError((r.status, data[:300]))
    return json.loads(data)


def command(args, timeout=480):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return dict(args=args, code=p.returncode, stdout=p.stdout, stderr=p.stderr[:2000])
    except subprocess.TimeoutExpired as e:
        return dict(args=args, timeout=True, stdout=(e.stdout or b'').decode(errors='replace') if isinstance(e.stdout, bytes) else e.stdout)


mode = sys.argv[1]
result = dict(time=datetime.datetime.now().astimezone().isoformat(), mode=mode)
if mode == 'images':
    result['images'] = api('/images/json?all=1')
    result['containers'] = api('/containers/json?all=1&size=1')
    result['volumes'] = api('/volumes')
elif mode == 'df':
    result['df'] = api('/system/df')
elif mode == 'df_images':
    try:
        result['df'] = api('/system/df?type=image', timeout=120)
    except (TimeoutError, OSError, RuntimeError) as e:
        result['error_type'] = type(e).__name__
        result['error_detail'] = str(e)[:500]
        result['reason'] = 'Image-only storage accounting unavailable within 120 seconds'
elif mode == 'filtered':
    filters = {'reference': ['*lizh639*', '*lhtb*', '*longcli*', '*bestfgs*', '*kz*', '*tb4*', 'hb__*']}
    result['images'] = api('/images/json?filters=' + urllib.parse.quote(json.dumps(filters)))
elif mode == 'storage':
    home = Path.home().resolve()
    result['home'] = str(home)
    result['mounts'] = command(['findmnt', '-o', 'TARGET,SOURCE,FSTYPE,OPTIONS'])
    result['home_du'] = command(['ionice', '-c', '3', 'nice', '-n', '19', 'du', '-x', '-B1', '--max-depth=1', str(home)])
    for parent in ('/var/tmp', '/tmp'):
        paths = []
        for p in Path(parent).iterdir():
            try:
                if p.lstat().st_uid == os.getuid():
                    paths.append(str(p))
            except OSError:
                pass
        result[parent] = command(['ionice', '-c', '3', 'nice', '-n', '19', 'du', '-x', '-B1', '-s', '--', *paths]) if paths else dict(stdout='')
    result['disk'] = command(['df', '-B1', '/', str(home)])
elif mode == 'processes':
    result['user_processes'] = command(['ps', '-u', str(os.getuid()), '-o', 'pid,ppid,stat,pcpu,pmem,rss,etimes,comm', '--sort=-rss'])
    result['pullers'] = []
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():
            continue
        try:
            args = p.joinpath('cmdline').read_bytes().split(b'\0')
            # Expose only image names from literal docker pull commands, never full command lines.
            if len(args) >= 3 and Path(os.fsdecode(args[0])).name == 'docker' and args[1] == b'pull':
                result['pullers'].append(dict(pid=int(p.name), uid=p.stat().st_uid, image=os.fsdecode(args[-2] if not args[-1] else args[-1])))
        except OSError:
            pass
elif mode == 'details':
    home = Path.home().resolve()
    roots = [home]
    roots.extend(p for p in Path('/var/tmp').iterdir() if p.is_dir() and p.stat().st_uid == os.getuid())
    result['du'] = command(['ionice', '-c', '3', 'nice', '-n', '19', 'du', '-x', '-B1', '--max-depth=2', '--', *map(str, roots)])
    result['cache'] = command(['du', '-x', '-B1', '--max-depth=2', str(home / '.cache'), str(home / '.npm')])
    result['user_processes'] = command(['ps', '-u', str(os.getuid()), '-o', 'pid,ppid,stat,pcpu,pmem,rss,etimes,comm', '--sort=-rss'])
elif mode == 'ownership':
    roots = [Path.home().resolve()]
    roots.extend(p for p in Path('/var/tmp').iterdir() if p.is_dir() and p.stat().st_uid == os.getuid())
    skip = {'.git', 'node_modules', '.venv', 'venv', 'runtime', 'test-env', 'upstream', 'sources', 'official', 'offline-cache', 'offline-source', '__pycache__', '.cache', '.npm'}
    records = []
    count = 0
    for root in roots:
        for parent, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in skip]
            count += 1
            if 'owned.json' not in files:
                continue
            p = Path(parent) / 'owned.json'
            try:
                if p.stat().st_size > 5_000_000:
                    continue
                d = json.loads(p.read_text())
                records.append(dict(path=str(p), uid=p.stat().st_uid, owner=d.get('owner'), images=d.get('images', []), containers=d.get('containers', [])))
            except (OSError, ValueError):
                pass
    result['directories_scanned'] = count
    result['owned'] = records
elif mode == 'final':
    result['containers'] = api('/containers/json?all=1&size=1')
    result['disk'] = command(['df', '-B1', '/', str(Path.home().resolve())])
    result['memory'] = command(['free', '-b'])
    result['processes'] = command(['ps', '-u', str(os.getuid()), '-o', 'pid,ppid,stat,pcpu,pmem,rss,etimes,comm', '--sort=-rss'])
    uid = os.getuid()
    excluded = {os.getpid(), os.getppid()}
    processes = []
    for p in Path('/proc').iterdir():
        if not p.name.isdigit() or int(p.name) in excluded:
            continue
        try:
            if p.stat().st_uid != uid:
                continue
            status = p.joinpath('status').read_text()
            comm = p.joinpath('comm').read_text().strip()
            if comm in {'sshd', 'ps'}:
                continue
            rss = next((int(line.split()[1]) * 1024 for line in status.splitlines() if line.startswith('VmRSS:')), 0)
            processes.append(dict(pid=int(p.name), name=comm, rss_bytes=rss))
        except OSError:
            pass
    result['background_user_processes'] = processes
    result['gpu_devices'] = [str(p) for p in Path('/dev').glob('nvidia*')]
print(json.dumps(result, ensure_ascii=False))
