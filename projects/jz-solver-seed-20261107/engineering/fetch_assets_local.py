"""Use the workstation network for public, immutable environment assets."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import tarfile
import threading
import time
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parent
PLAN = json.loads((ROOT/'assets-to-fetch.json').read_text())
REVISION = PLAN['revision']
OUT = ROOT/'verified-transfer'
OUT.mkdir(exist_ok=True)
LOCK = threading.Lock()
METADATA = {}


def fetch(url):
    suffix = urllib.parse.unquote(urllib.parse.urlsplit(url).path.split('/resolve/main/', 1)[1])
    folder = suffix.rsplit('/', 1)[0]
    error = None
    for host in ['huggingface.co', 'hf-mirror.com']:
        try:
            key = host + '/' + folder
            with LOCK:
                metadata = METADATA.get(key)
            if metadata is None:
                endpoint = 'https://' + host + '/api/datasets/xlangai/ubuntu_osworld_file_cache/tree/' + REVISION + '/' + urllib.parse.quote(folder, safe='/')
                with urllib.request.urlopen(endpoint, timeout=20) as response:
                    metadata = json.load(response)
                with LOCK:
                    METADATA[key] = metadata
            item = next(x for x in metadata if x.get('path') == suffix and x.get('type') == 'file')
            if item['size'] > 256*1024*1024:
                raise ValueError('bounded download size exceeded')
            endpoint = 'https://' + host + '/datasets/xlangai/ubuntu_osworld_file_cache/resolve/' + REVISION + '/' + urllib.parse.quote(suffix, safe='/')
            with urllib.request.urlopen(endpoint, timeout=30) as response:
                data = response.read(item['size'] + 1)
            if len(data) != item['size']:
                raise ValueError('asset length mismatch')
            sha = hashlib.sha256(data).hexdigest()
            if item.get('lfs'):
                expected = item['lfs'].get('oid') or item['lfs'].get('sha256')
                actual = sha
                kind = 'lfs_sha256'
            else:
                expected = item['oid']
                actual = hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
                kind = 'git_blob_sha1'
            if actual != expected:
                raise ValueError('fixed repository object hash mismatch')
            name = hashlib.sha256(url.encode()).hexdigest()
            (OUT/name).write_bytes(data)
            return {'url': url, 'status': 'verified', 'record': {'name': name, 'sha256': sha,
                    'bytes': len(data), 'revision': REVISION},
                    'proof': {'kind': kind, 'expected': expected, 'host': host}}
        except Exception as exc:
            error = type(exc).__name__ + ': ' + str(exc)[:250]
    return {'url': url, 'status': 'failed', 'error': error}


def main():
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for result in pool.map(fetch, PLAN['urls']):
            results.append(result)
            (OUT/'manifest.json').write_text(json.dumps({'revision': REVISION, 'results': results}, indent=2))
            print(json.dumps({'done': len(results), 'status': result['status'],
                              'file': result['url'].rsplit('/', 1)[-1]}), flush=True)
    archive = ROOT/'verified-assets-transfer.tar.gz'
    with tarfile.open(archive, 'w:gz') as tar:
        tar.add(OUT/'manifest.json', arcname='manifest.json')
        for result in results:
            if result['status'] == 'verified':
                name = result['record']['name']
                tar.add(OUT/name, arcname=name)
    print(json.dumps({'finished': True, 'verified': sum(r['status']=='verified' for r in results),
                      'failed': sum(r['status']=='failed' for r in results),
                      'archive_bytes': archive.stat().st_size}), flush=True)


if __name__ == '__main__':
    main()
