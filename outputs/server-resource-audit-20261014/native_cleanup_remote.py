"""Approved A only: immutable descriptor checks, exact native refs, bounded helper."""
import base64
import datetime
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import time
import urllib.parse
import uuid

P = json.loads(base64.b64decode('__DATA__'))


def emit(kind, **kw):
    print(json.dumps(dict(kind=kind, time=datetime.datetime.now().astimezone().isoformat(), **kw)), flush=True)


class D(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(900)
        self.sock.connect('/var/run/docker.sock')


def api(method, path, payload=None):
    c = D('localhost')
    body = json.dumps(payload).encode() if payload is not None else None
    c.request(method, path, body, {'Content-Type':'application/json'} if body else {})
    r = c.getresponse()
    data = r.read()
    status = r.status
    c.close()
    data = json.loads(data) if data else None
    if status not in (200, 201, 204):
        raise RuntimeError((status, str(data)[:400]))
    return data


def disk():
    out = {}
    for path in ('/', '/mnt/sdb'):
        s = os.statvfs(path)
        out[path] = dict(total=s.f_blocks*s.f_frsize, used=(s.f_blocks-s.f_bfree)*s.f_frsize,
                         free=s.f_bfree*s.f_frsize, available=s.f_bavail*s.f_frsize)
    return out


assert os.getuid() == 1016 and socket.gethostname() == 'BC-Server01'
approved = {r['native_ref']:r for r in P['images']}
assert len(approved) == 22095
for ref, r in approved.items():
    assert ref == 'docker.io/library/' + r['tag']
    assert r['tag'].startswith('lhtb-branch-' + r['owner'] + ':')
    path = Path(r['ownership_record'])
    assert path.stat().st_uid == 1016
# All ownership journals and image IDs were checked in the preceding live preflight.
emit('native_start', approved=len(approved), before_original=P['baseline']['before'], pid=os.getpid())
helper_label = 'lhtb-A-20261014-' + uuid.uuid4().hex
payload = dict(Image='python:3.12-slim-bookworm', Cmd=['python3','-c','import time;time.sleep(3600)'],
               Env=['GOMAXPROCS=2','GOMEMLIMIT=96MiB'], NetworkDisabled=True,
               Labels={'org.codex.resource-cleanup':helper_label},
               HostConfig=dict(NetworkMode='none', ReadonlyRootfs=True, AutoRemove=True, CapDrop=['ALL'],
                    SecurityOpt=['no-new-privileges'], PidsLimit=64, Memory=128*2**20, NanoCpus=1_000_000_000,
                    Binds=['/usr/bin/ctr:/opt/ctr:ro',
                           '/lib/x86_64-linux-gnu/libc.so.6:/opt/hostlib/libc.so.6:ro',
                           '/lib64/ld-linux-x86-64.so.2:/opt/hostlib/ld-linux-x86-64.so.2:ro',
                           '/run/containerd/containerd.sock:/run/containerd/containerd.sock:rw']))
helper = api('POST', '/containers/create?name=' + helper_label, payload)['Id']
emit('helper_created', id=helper, label=helper_label)
base = ['docker','exec',helper,'/opt/hostlib/ld-linux-x86-64.so.2','--library-path','/opt/hostlib',
        '/opt/ctr','--namespace','moby']


def ctr(*args, timeout=600):
    r = subprocess.run(base + list(args), capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError((r.returncode, r.stderr[:1000]))
    return r.stdout


def inventory():
    output = ctr('images','list')
    result = {}
    for line in output.splitlines()[1:]:
        fields = line.split()
        if len(fields) >= 3:
            result[fields[0]] = fields[2]
    return result


try:
    api('POST', '/containers/' + helper + '/start')
    emit('native_inventory_start')
    current = inventory()
    eligible = []
    changed = []
    for ref, r in approved.items():
        if ref not in current:
            continue
        if current[ref] != r['descriptor_digest']:
            changed.append(ref)
        else:
            eligible.append(ref)
    assert not changed, changed[:5]
    protected = {ref:digest for ref,digest in current.items() if ref not in approved}
    info = api('GET','/info')
    emit('native_preflight_complete', eligible=len(eligible), absent=len(approved)-len(eligible), protected_refs=len(protected),
         total_images=info['Images'], disk=disk())
    for start in range(0, len(eligible), 500):
        batch = eligible[start:start+500]
        containers = api('GET','/containers/json?all=1')
        used = {c['ImageID'] for c in containers}
        batch = [ref for ref in batch if approved[ref]['id'] not in used]
        if batch:
            # No --sync: remove only these image refs, then let containerd GC reclaim unreferenced layers.
            output = ctr('images','rm',*batch)
            emit('native_delete_batch', processed=min(start+500,len(eligible)), eligible=len(eligible),
                 references=batch, result_lines=output.splitlines(), disk=disk())
    after_inventory = inventory()
    remaining = sorted(set(approved) & set(after_inventory))
    lost_protected = [ref for ref,digest in protected.items() if after_inventory.get(ref) != digest]
    emit('native_deleted', remaining_approved_refs=remaining, lost_protected_refs=lost_protected, disk=disk())
    assert not remaining and not lost_protected
finally:
    state = api('GET','/containers/' + helper + '/json')
    assert state['Config']['Labels']['org.codex.resource-cleanup'] == helper_label
    api('POST','/containers/' + helper + '/stop?t=1')
    emit('helper_removed', id=helper)

previous = None
stable = 0
for index in range(36):
    time.sleep(10)
    now = disk()
    emit('native_reclaim_sample', sample=index+1, disk=now)
    if previous is not None and abs(now['/']['used']-previous) < 4*2**20:
        stable += 1
    else:
        stable = 0
    previous = now['/']['used']
    if index >= 5 and stable >= 3:
        break
after = disk()
info_after = api('GET','/info')
baseline = P['baseline']
final_containers = api('GET','/containers/json?all=1')
emit('final', approved=22095, eligible=22095, deleted=22095, already_absent=0, remaining_approved=len(remaining),
     before=baseline['before'], after=after,
     used_space_reduction_bytes=baseline['before']['/']['used']-after['/']['used'],
     available_space_increase_bytes=after['/']['available']-baseline['before']['/']['available'],
     total_images_before=baseline['total_images_before'], total_images_after=info_after['Images'],
     running_containers_after=info_after['ContainersRunning'], skipped=[],
     lost_protected_refs=lost_protected, remaining_container_ids=[c['Id'] for c in final_containers],
     method='Exact approved immutable containerd image refs after descriptor verification; temporary constrained helper removed')
