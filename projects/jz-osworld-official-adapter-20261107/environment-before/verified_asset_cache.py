"""Experiment-only verified cache for the frozen OSWorld benchmark asset set."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

import requests
from filelock import FileLock

ROOT = Path(__file__).resolve().parents[3]
PREFIX = "https://huggingface.co/datasets/xlangai/ubuntu_osworld_file_cache/resolve/main/"
MIRROR = "https://hf-mirror.com/datasets/xlangai/ubuntu_osworld_file_cache/resolve/"
REVISION = "1e112283c4ecb08d6fed8069bca7de74fa2f12aa"
CACHE = ROOT / "verified-assets"


def stage_asset(url, cache_path):
    if not url.startswith(PREFIX):
        return
    destination = Path(cache_path)
    name = hashlib.sha256(url.encode()).hexdigest()
    CACHE.mkdir(exist_ok=True)
    blob = CACHE / name
    record = CACHE / (name + ".json")
    with FileLock(str(CACHE / (name + ".lock")), timeout=600):
        if not blob.exists() or not record.exists():
            _fetch(url, blob, record)
        evidence = json.loads(record.read_text())
        with blob.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != evidence["sha256"] or evidence["revision"] != REVISION:
            raise RuntimeError("OSWorld verified asset cache integrity check failed")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(blob, destination)


def _fetch(url, blob, record):
    mirror_url = MIRROR + REVISION + "/" + url[len(PREFIX):]
    with requests.Session() as session:
        session.trust_env = False
        with session.get(mirror_url, stream=True, timeout=(15, 120)) as response:
            response.raise_for_status()
            headers = [r.headers for r in [*response.history, response]]
            commits = {h.get("x-repo-commit") for h in headers if h.get("x-repo-commit")}
            linked = next((h["x-linked-etag"] for h in headers if "x-linked-etag" in h), None)
            etag = (linked or response.headers.get("etag", "")).strip('"')
            if commits != {REVISION} or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", etag):
                raise RuntimeError("OSWorld mirror asset revision or content ID missing")
            size = int(response.headers.get("content-length", "0"))
            with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as temporary:
                temp = Path(temporary.name)
                try:
                    for chunk in response.iter_content(1024 * 1024):
                        temporary.write(chunk)
                    temporary.close()
                    length = temp.stat().st_size
                    if length <= 0 or (size and size != length):
                        raise RuntimeError("OSWorld asset length mismatch")
                    sha256 = hashlib.sha256()
                    git_blob = hashlib.sha1(f"blob {length}\0".encode())
                    with temp.open("rb") as stream:
                        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                            sha256.update(chunk)
                            git_blob.update(chunk)
                    expected = git_blob.hexdigest() if len(etag) == 40 else sha256.hexdigest()
                    if expected != etag:
                        raise RuntimeError("OSWorld mirror content ID mismatch")
                    os.replace(temp, blob)
                    record.write_text(json.dumps(dict(url=url, revision=REVISION, content_id=etag,
                                                      bytes=length, sha256=sha256.hexdigest())) + "\n")
                finally:
                    temp.unlink(missing_ok=True)
