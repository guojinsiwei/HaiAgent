"""Delete two LHTB base images listed in the user's own task resources."""
import base64
import datetime
import http.client
import json
import os
import socket
import subprocess
import time
import uuid

P = json.loads(base64.b64decode('__DATA__'))


def emit(kind, **data):
    print(json.dumps(dict(kind=kind, time=datetime.datetime.now().astimezone().isoformat(), **data)), flush=True)


class Docker(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(120)
        self.sock.connect('/var/run/docker.sock')


def api(method, path, payload=None):
    c = Docker('localhost')
    body = json.dumps(payload).encode() if payload is not None else None
    c.request(method, path, body, {'Content-Type': 'application/json'} if body else {})
    r = c.getresponse()
    data = r.read()
    code = r.status
    c.close()
    data = json.loads(data) if data else None
    if code not in (200, 201, 204):
        raise RuntimeError((code, str(data)[:400]))
    return data


def disk():
    out = {}
    for path in ('/', '/mnt/sdb'):
        s = os.statvfs(path)
        out[path] = dict(total=s.f_blocks*s.f_frsize,
                         used=(s.f_blocks-s.f_bfree)*s.f_frsize,
                         free=s.f_bfree*s.f_frsize,
                         available=s.f_bavail*s.f_frsize)
    return out


def normalize(ref):
    first = ref.split('/')[0]
    if '.' in first or ':' in first or first == 'localhost':
        return ref
    if '/' not in ref:
        return 'docker.io/library/' + ref
    return 'docker.io/' + ref


assert os.getuid() == 1016 and socket.gethostname() == 'BC-Server01'
records = P['images']
assert len(records) == 2 and len({r['id'] for r in records}) == 2
for r in records:
    assert r['container_references'] == 0
    assert r['evidence']
    assert r['tags'] and any(t.startswith('zli12321/lhtb-su2-airfoil-regression:') or
                             t.startswith('zli12321/lhtb-spice-ephemeris-regression:') for t in r['tags'])
    assert all(t.startswith('zli12321/lhtb-') or t.startswith('dockerproxy.net/zli12321/lhtb-')
               for t in r['tags'])

before = disk()
images = {r['Id']: r for r in api('GET', '/images/json?all=1')}
containers = api('GET', '/containers/json?all=1')
used = {r['ImageID'] for r in containers}
missing = []
changed = []
in_use = []
for r in records:
    live = images.get(r['id'])
    if live is None:
        missing.append(r['id'])
        continue
    if (live['Descriptor']['digest'] != r['descriptor']['digest'] or
            set(live.get('RepoTags') or []) != set(r['tags']) or
            set(live.get('RepoDigests') or []) != set(r['digests'])):
        changed.append(r['id'])
    if r['id'] in used or live.get('Containers'):
        in_use.append(r['id'])
emit('preflight', expected=2, missing=missing, changed=changed, in_use=in_use,
     container_ids=[r['Id'] for r in containers], before=before)
assert not changed and not in_use

label = 'codex-lhtb-final2-20261014-' + uuid.uuid4().hex
payload = dict(Image='python:3.12-slim-bookworm', Cmd=['python3', '-c', 'import time;time.sleep(3600)'],
               Env=['GOMAXPROCS=2', 'GOMEMLIMIT=96MiB'], NetworkDisabled=True,
               Labels={'org.codex.resource-cleanup': label},
               HostConfig=dict(NetworkMode='none', ReadonlyRootfs=True, AutoRemove=True,
                               CapDrop=['ALL'], SecurityOpt=['no-new-privileges'],
                               PidsLimit=64, Memory=128*2**20, NanoCpus=1_000_000_000,
                               Binds=['/usr/bin/ctr:/opt/ctr:ro',
                                      '/lib/x86_64-linux-gnu/libc.so.6:/opt/hostlib/libc.so.6:ro',
                                      '/lib64/ld-linux-x86-64.so.2:/opt/hostlib/ld-linux-x86-64.so.2:ro',
                                      '/run/containerd/containerd.sock:/run/containerd/containerd.sock:rw']))
helper = api('POST', '/containers/create?name=' + label, payload)['Id']
base = ['docker', 'exec', helper, '/opt/hostlib/ld-linux-x86-64.so.2',
        '--library-path', '/opt/hostlib', '/opt/ctr', '--namespace', 'moby']


def ctr(*args):
    p = subprocess.run(base + list(args), capture_output=True, text=True, timeout=180)
    if p.returncode:
        raise RuntimeError((p.returncode, p.stderr[-1000:]))
    return p.stdout


def inventory():
    result = {}
    for line in ctr('images', 'list').splitlines()[1:]:
        f = line.split()
        if len(f) >= 3:
            result[f[0]] = f[2]
    return result


try:
    api('POST', '/containers/' + helper + '/start')
    current = inventory()
    delete = []
    unexpected = {}
    absent_refs = {}
    for r in records:
        if r['id'] in missing:
            continue
        expected = {normalize(x) for x in r['tags'] + r['digests']}
        expected |= set(r['tags'] + r['digests'])
        digest = r['descriptor']['digest']
        present = {ref for ref in expected if current.get(ref) == digest}
        alien = [ref for ref, value in current.items() if value == digest and ref not in expected]
        if alien:
            unexpected[r['id']] = alien
        if not present:
            absent_refs[r['id']] = list(expected)
        delete.extend(sorted(present))
    emit('native_preflight', refs=len(delete), images=len(records)-len(missing),
         unexpected=unexpected, absent_refs=absent_refs)
    assert not unexpected and not absent_refs
    protected = {ref: digest for ref, digest in current.items() if ref not in delete}
    for start in range(0, len(delete), 50):
        batch = delete[start:start+50]
        live_containers = api('GET', '/containers/json?all=1')
        assert not ({r['ImageID'] for r in live_containers} & {r['id'] for r in records})
        result = ctr('images', 'rm', *batch)
        emit('deleted_batch', refs=batch, result_lines=result.splitlines(), disk=disk())
    after_refs = inventory()
    remaining_refs = sorted(set(delete) & set(after_refs))
    lost_protected = [r for r, digest in protected.items() if after_refs.get(r) != digest]
    emit('native_result', remaining_refs=remaining_refs, lost_protected=lost_protected)
    assert not remaining_refs and not lost_protected
finally:
    live = api('GET', '/containers/' + helper + '/json')
    assert live['Config']['Labels']['org.codex.resource-cleanup'] == label
    api('POST', '/containers/' + helper + '/stop?t=1')
    emit('helper_removed', id=helper)

previous = None
stable = 0
for index in range(24):
    time.sleep(10)
    now = disk()
    emit('reclaim_sample', sample=index+1, disk=now)
    if previous is not None and abs(now['/']['used']-previous) < 4*2**20:
        stable += 1
    else:
        stable = 0
    previous = now['/']['used']
    if index >= 5 and stable >= 3:
        break
after = disk()
final_images = {r['Id'] for r in api('GET', '/images/json?all=1')}
final_containers = api('GET', '/containers/json?all=1')
remaining = [r['id'] for r in records if r['id'] in final_images]
emit('final', expected=2, already_missing=len(missing), remaining=remaining,
     image_count_after=len(final_images), before=before, after=after,
     root_used_reduction_bytes=before['/']['used']-after['/']['used'],
     root_available_increase_bytes=after['/']['available']-before['/']['available'],
     container_ids_after=[r['Id'] for r in final_containers])
