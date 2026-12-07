"""Fetch only frozen tasks' public environment files; verify pinned Git/LFS bytes."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import threading
import time
import urllib.parse
import urllib.request

BASE = Path('/data/share/lizh639/jz-live-validation-20261104')
INTEGRATION = BASE / 'cua-lite-integration-20261107'
ROOT = BASE / 'lite-osworld-solver-glm-20261107'
CACHE = BASE / 'osworld-online-100-20261106/verified-assets'
INDEX = INTEGRATION / 'verified-file-index.json'
REVISION = '1e112283c4ecb08d6fed8069bca7de74fa2f12aa'
PREFIX = 'https://huggingface.co/datasets/xlangai/ubuntu_osworld_file_cache/resolve/main/'
MIRROR = 'https://hf-mirror.com'
LOCK = threading.Lock()


def fetch_json(url):
    with urllib.request.urlopen(url, timeout=20) as response:
        return json.load(response)


def atomic(path, value):
    temp = path.with_name(path.name + '.prefetch.tmp')
    temp.write_text(json.dumps(value, indent=2))
    temp.replace(path)


def strings(value):
    if isinstance(value, str):
        if value.startswith(PREFIX):
            yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)


def download(url):
    suffix = urllib.parse.unquote(urllib.parse.urlsplit(url).path.split('/resolve/main/', 1)[1])
    folder = suffix.rsplit('/', 1)[0]
    metadata = fetch_json(MIRROR + '/api/datasets/xlangai/ubuntu_osworld_file_cache/tree/'
                          + REVISION + '/' + urllib.parse.quote(folder, safe='/'))
    item = next(x for x in metadata if x.get('path') == suffix and x.get('type') == 'file')
    if item['size'] > 256 * 1024 * 1024:
        raise ValueError('asset exceeds bounded prefetch size')
    source = MIRROR + '/datasets/xlangai/ubuntu_osworld_file_cache/resolve/' + REVISION + '/' + urllib.parse.quote(suffix, safe='/')
    with urllib.request.urlopen(source, timeout=30) as response:
        data = response.read(item['size'] + 1)
    if len(data) != item['size']:
        raise ValueError('asset length mismatch')
    sha = hashlib.sha256(data).hexdigest()
    if item.get('lfs'):
        expected = item['lfs'].get('oid') or item['lfs'].get('sha256')
        actual = sha
    else:
        expected = item['oid']
        actual = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
    if actual != expected:
        raise ValueError('pinned repository object hash mismatch')
    name = hashlib.sha256(url.encode()).hexdigest()
    path = CACHE / name
    temp = path.with_name(name + '.prefetch.tmp')
    temp.write_bytes(data)
    temp.replace(path)
    record = {'name': name, 'bytes': len(data), 'sha256': sha, 'revision': REVISION}
    with LOCK:
        index = json.loads(INDEX.read_text())
        index[url] = record
        atomic(INDEX, index)
        atomic(path.with_suffix('.json'), {**record, 'url': url, 'source': source,
                                         'content_id': expected, 'verification': 'pinned Git/LFS object'})
    return record


def main():
    selected = {t['task_id'] for t in json.loads((ROOT/'prepared/plan.json').read_text())['tasks']}
    urls = set()
    catalog = INTEGRATION/'cua-lite/lite/gym/envs/lite/osworld/data/eval.jsonl'
    for line in catalog.open():
        row = json.loads(line)
        if row['task_id'] in selected:
            # Oracle actions are deliberately excluded from resource discovery.
            for key in ['config', 'evaluator']:
                urls.update(strings(row['metadata'].get(key, {})))
    known = json.loads(INDEX.read_text())
    missing = sorted(urls - known.keys(), key=lambda u: (not ('gold' in u.lower()), u))
    status = {'started': time.time(), 'total_task_urls': len(urls), 'already_indexed': len(urls & known.keys()),
              'pending': len(missing), 'results': [], 'model_calls': 0, 'gui_actions': 0}
    report = ROOT/'maintenance/prefetch-assets-v2.json'
    atomic(report, status)
    def job(url):
        try:
            record = download(url)
            return {'url': url, 'status': 'cached', 'bytes': record['bytes']}
        except Exception as error:
            return {'url': url, 'status': 'failed', 'error': type(error).__name__ + ': ' + str(error)[:400]}
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for result in pool.map(job, missing):
            status['results'].append(result)
            status['pending'] -= 1
            atomic(report, status)
            print(json.dumps(result), flush=True)
    status['finished'] = time.time()
    atomic(report, status)


if __name__ == '__main__':
    main()
