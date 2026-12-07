"""Delete only the explicitly approved A manifest, through Docker's API."""
import base64
import concurrent.futures
import datetime
import http.client
import json
import os
from pathlib import Path
import re
import socket
import time
import urllib.parse

PAYLOAD = json.loads(base64.b64decode('__PAYLOAD_BASE64__'))


def emit(kind, **fields):
    print(json.dumps(dict(kind=kind, time=datetime.datetime.now().astimezone().isoformat(), **fields), ensure_ascii=False), flush=True)


class Docker(http.client.HTTPConnection):
    def __init__(self, timeout=900):
        super().__init__('localhost', timeout=timeout)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect('/var/run/docker.sock')


def request(method, path, timeout=900):
    c = Docker(timeout)
    try:
        c.request(method, path)
        response = c.getresponse()
        data = response.read()
        return response.status, json.loads(data) if data else None
    finally:
        c.close()


def get(path):
    status, data = request('GET', path)
    if status != 200:
        raise RuntimeError(f'Docker GET {status}: {str(data)[:300]}')
    return data


def disks():
    result = {}
    for path in ('/', '/mnt/sdb'):
        s = os.statvfs(path)
        result[path] = dict(total=s.f_blocks*s.f_frsize, used=(s.f_blocks-s.f_bfree)*s.f_frsize,
                            free=s.f_bfree*s.f_frsize, available=s.f_bavail*s.f_frsize)
    return result


assert os.getuid() == 1016
assert PAYLOAD['server'] == 'BC-Server01' and socket.gethostname() == 'BC-Server01'
approved = PAYLOAD['images']
assert len(approved) == 22095
assert len({r['id'] for r in approved}) == len(approved)
for record in approved:
    assert re.fullmatch(r'sha256:[a-f0-9]{64}', record['id'])
    assert re.fullmatch(r'[a-f0-9]{32}', record['owner'])
    assert record['tags'] and all(re.fullmatch(r'lhtb-branch-[a-f0-9]{32}:[a-f0-9]{32}', tag) for tag in record['tags'])
    assert all(tag.startswith('lhtb-branch-' + record['owner'] + ':') for tag in record['tags'])

emit('preflight_start', approved_count=len(approved), authorization=PAYLOAD['authorization'])
journals = {}
for record in approved:
    path = record['ownership_record']
    if path not in journals:
        p = Path(path)
        real = str(p.resolve(strict=True))
        assert real.startswith(('/mnt/sdb/home/lizh639/', '/var/tmp/lizh639-'))
        assert p.stat().st_uid == 1016 and p.stat().st_size < 5_000_000
        d = json.loads(p.read_text())
        journals[path] = (d.get('owner'), set(d.get('images', [])))
    owner, ids = journals[path]
    assert owner == record['owner'] and record['id'] in ids

filters = urllib.parse.quote(json.dumps({'label': ['org.bestfgs.lhtb.trial']}))
inventory = get('/images/json?all=1&filters=' + filters)
current = {r['Id']: r for r in inventory}
containers = get('/containers/json?all=1')
referenced = {r['ImageID'] for r in containers}
eligible = []
skipped = []
for record in approved:
    image = current.get(record['id'])
    reason = None
    if image is None:
        reason = 'already_absent_before_cleanup'
    elif (image.get('Labels') or {}).get('org.bestfgs.lhtb.trial') != record['owner']:
        reason = 'ownership_label_changed'
    elif not image.get('RepoTags') or set(image['RepoTags']) != set(record['tags']):
        reason = 'tags_changed_since_approval_manifest'
    elif record['id'] in referenced or image.get('Containers', 0) > 0:
        reason = 'container_reference'
    if reason:
        skipped.append(dict(id=record['id'], reason=reason))
    else:
        eligible.append(record)
eligible.sort(key=lambda r: current[r['id']]['Created'], reverse=True)
before = disks()
info = get('/info')
emit('preflight_complete', eligible=len(eligible), skipped=skipped, journals=len(journals),
     containers=len(containers), running_containers=info['ContainersRunning'], before=before,
     total_images_before=info['Images'], docker_root=info['DockerRootDir'])


def remove(record):
    try:
        # No force: Docker refuses deletion if any container now references it.
        # noprune preserves untagged parent/base images outside approved A.
        status, data = request('DELETE', '/images/' + record['id'] + '?force=false&noprune=true', timeout=180)
        return dict(id=record['id'], status=status, response=data)
    except (OSError, TimeoutError, ValueError) as e:
        return dict(id=record['id'], status='error', error_type=type(e).__name__, error=str(e)[:300])


pending = eligible
deleted = set()
already_absent = set()
unresolved = []
started = time.monotonic()
for pass_number in range(1, 4):
    failed = []
    batch = []
    last_emit = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(remove, r): r for r in pending}
        for f in concurrent.futures.as_completed(futures):
            r = f.result()
            batch.append(r)
            if r['status'] == 200:
                deleted.add(r['id'])
            elif r['status'] == 404:
                already_absent.add(r['id'])
            else:
                failed.append(futures[f])
                unresolved.append(r)
            if len(batch) >= 100 or time.monotonic() - last_emit >= 10:
                emit('delete_batch', pass_number=pass_number, deleted=len(deleted), already_absent=len(already_absent),
                     failures_this_pass=len(failed), elapsed_seconds=round(time.monotonic()-started, 1),
                     disk=disks()['/'], results=batch)
                batch = []
                last_emit = time.monotonic()
    if batch:
        emit('delete_batch', pass_number=pass_number, deleted=len(deleted), already_absent=len(already_absent),
             failures_this_pass=len(failed), elapsed_seconds=round(time.monotonic()-started, 1), disk=disks()['/'], results=batch)
    pending = failed
    if not pending:
        break
    emit('retry_pass', next_pass=pass_number+1, pending=len(pending))

remaining_inventory = get('/images/json?all=1&filters=' + filters)
remaining = {r['Id'] for r in remaining_inventory} & {r['id'] for r in approved}
emit('deletion_complete', deleted=len(deleted), already_absent=len(already_absent), remaining_approved=sorted(remaining),
     skipped=skipped, unresolved=[r for r in unresolved if r['id'] in remaining], disk=disks())

# Containerd reclaims unreferenced content/snapshots asynchronously.
previous = None
stable = 0
for index in range(12):
    time.sleep(10)
    now = disks()
    emit('reclaim_sample', sample=index+1, disk=now)
    if previous is not None and abs(now['/']['used']-previous) < 4*1024*1024:
        stable += 1
    else:
        stable = 0
    previous = now['/']['used']
    if index >= 2 and stable >= 2:
        break
after = disks()
info_after = get('/info')
emit('final', approved=len(approved), eligible=len(eligible), deleted=len(deleted), already_absent=len(already_absent),
     remaining_approved=len(remaining), before=before, after=after,
     used_space_reduction_bytes=before['/']['used']-after['/']['used'],
     available_space_increase_bytes=after['/']['available']-before['/']['available'],
     total_images_before=info['Images'], total_images_after=info_after['Images'],
     running_containers_after=info_after['ContainersRunning'], skipped=skipped)
