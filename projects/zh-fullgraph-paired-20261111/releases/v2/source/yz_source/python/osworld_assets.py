"""Verified immutable OSWorld assets; bounded GET fallback, never GUI retries."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time

PREFIX = 'https://huggingface.co/datasets/xlangai/ubuntu_osworld_file_cache/resolve/main/'
REVISION = '1e112283c4ecb08d6fed8069bca7de74fa2f12aa'
ORIGINS = ('https://huggingface.co', 'https://hf-mirror.com')


def _atomic_json(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(json.dumps(value, sort_keys=True).encode())
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def fetch_asset(url, blob, record, *, session_factory=None, deadline_seconds=300):
    import requests
    if not url.startswith(PREFIX):
        raise ValueError('only the frozen OSWorld asset namespace is supported')
    blob, record = Path(blob), Path(record)
    blob.parent.mkdir(parents=True, exist_ok=True)
    factory = session_factory or requests.Session
    deadline = time.monotonic() + deadline_seconds
    errors = []
    # Official immutable URL first. A mirror only supplies bytes bound to the
    # same revision and content ID. HTTP GETs have no benchmark/GUI side effects.
    with factory() as session:
        session.trust_env = False
        for origin in ORIGINS:
            target = origin+'/datasets/xlangai/ubuntu_osworld_file_cache/resolve/'+REVISION+'/'+url[len(PREFIX):]
            for attempt in range(2):
                temporary = None
                try:
                    remaining = deadline-time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError('asset download deadline exceeded')
                    with session.get(target, stream=True, headers={'Accept-Encoding':'identity'},
                                     timeout=(min(10, remaining), min(30, remaining))) as response:
                        response.raise_for_status()
                        headers = [r.headers for r in [*response.history, response]]
                        commits = {h['x-repo-commit'] for h in headers if h.get('x-repo-commit')}
                        linked = next((h['x-linked-etag'] for h in headers if h.get('x-linked-etag')), None)
                        etag = (linked or response.headers.get('etag', '')).strip('"')
                        if commits != {REVISION} or not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', etag):
                            raise ValueError('asset revision or content ID missing/mismatched')
                        encoded = response.headers.get('content-encoding', 'identity').lower() not in ('', 'identity')
                        size = int(response.headers.get('content-length', '0'))
                        with tempfile.NamedTemporaryFile(dir=blob.parent, delete=False) as stream:
                            temporary = Path(stream.name)
                            for chunk in response.iter_content(1024*1024):
                                if time.monotonic() >= deadline:
                                    raise TimeoutError('asset download deadline exceeded')
                                stream.write(chunk)
                        length = temporary.stat().st_size
                        # requests decodes Content-Encoding; wire Content-Length
                        # then describes different bytes. The content ID always
                        # verifies the final file, including encoded responses.
                        if length <= 0 or (not encoded and size and length != size):
                            raise ValueError('asset length mismatch')
                        sha256 = hashlib.sha256()
                        git_blob = hashlib.sha1(f'blob {length}\0'.encode())
                        with temporary.open('rb') as stream:
                            for chunk in iter(lambda: stream.read(1024*1024), b''):
                                sha256.update(chunk);git_blob.update(chunk)
                        actual = git_blob.hexdigest() if len(etag) == 40 else sha256.hexdigest()
                        if actual != etag:
                            raise ValueError('asset content ID mismatch')
                        os.replace(temporary, blob)
                        _atomic_json(record, {'url':url, 'revision':REVISION, 'content_id':etag,
                            'bytes':length, 'sha256':sha256.hexdigest(), 'origin':origin,
                            'content_encoding':response.headers.get('content-encoding','identity')})
                        return
                except (requests.RequestException, ValueError, TimeoutError) as error:
                    errors.append(type(error).__name__+': '+str(error)[:180])
                finally:
                    if temporary is not None:temporary.unlink(missing_ok=True)
                if time.monotonic() >= deadline:break
    raise RuntimeError('OSWorld asset unavailable after bounded verified GETs: '+'; '.join(errors))


def stage_asset(url, cache_path, cache_root, *, session_factory=None):
    if not url.startswith(PREFIX):
        return  # Other setup assets retain the official implementation.
    from filelock import FileLock
    cache = Path(cache_root);cache.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(url.encode()).hexdigest()
    blob, record = cache/name, cache/(name+'.json')
    with FileLock(str(cache/(name+'.lock')), timeout=600):
        valid = False
        if blob.exists() and record.exists():
            try:
                evidence = json.loads(record.read_text())
                with blob.open('rb') as stream:digest = hashlib.file_digest(stream, 'sha256').hexdigest()
                valid = (evidence['sha256']==digest and evidence['revision']==REVISION
                         and evidence['url']==url and evidence['bytes']==blob.stat().st_size)
            except (OSError, ValueError, KeyError):pass
        if not valid:
            # Preserve corrupt/incomplete cache evidence; no result/ledger is touched.
            for old in (blob, record):
                if old.exists():old.rename(old.with_name(old.name+'.invalid-'+str(time.time_ns())))
            fetch_asset(url, blob, record, session_factory=session_factory)
        destination = Path(cache_path);destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
            temporary = Path(stream.name)
        try:
            shutil.copyfile(blob, temporary)
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
