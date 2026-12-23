"""Repack two original wheels from an existing, SHA-pinned unpacked uv cache."""
import base64
import csv
import hashlib
import io
import json
import shutil
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

from tbnew.adapter import HERE, OLD, WHEELS, checked

CACHE = (HERE.parents[1] / "tb2-delta2-history5-dev6-20261213"
         / "dependency-cache/path-tracing/dependencies.tar")
PIN = "2d149308cc90996e551d72d45cf2b0099de703db478d8b800da6460db659d3f5"
PACKAGES = {"numpy-2.3.1": "zWSWAhhzdsCmSJw6Tth0m", "pillow-11.2.1": "nhALCUXfT1hBkkKAyxNCu"}
TAG = "cp313-cp313-manylinux_2_28_x86_64"


def pack(archive, name, cacheid):
    base = "kz-verifier/cache/archive-v0/" + cacheid + "/"
    record = name + ".dist-info/RECORD"
    meta = archive.extractfile(base + record).read()
    out = WHEELS / f"{name}-{TAG}.whl"
    with zipfile.ZipFile(out, "x", zipfile.ZIP_DEFLATED) as wheel:
        for path, digest, size in csv.reader(io.StringIO(meta.decode("utf-8"))):
            if path.startswith("/") or ".." in PurePosixPath(path).parts or path in wheel.namelist():
                raise ValueError(path)
            data = archive.extractfile(base + path).read()
            if path != record:
                actual = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
                if len(data) != int(size) or digest != "sha256=" + actual:
                    raise ValueError(f"Wheel RECORD mismatch {path}")
            if path.endswith(".dist-info/WHEEL") and ("Tag: " + TAG) not in data.decode():
                raise ValueError("Python ABI or architecture mismatch")
            wheel.writestr(zipfile.ZipInfo(path), data, compress_type=zipfile.ZIP_DEFLATED)
    return hashlib.sha256(out.read_bytes()).hexdigest()


if __name__ == "__main__":
    checked(OLD / "tb21/path-tracing/tests/test.sh",
            "a719dbb1ba7ae76df095e9d815941dfa4c55edaf11f173b9c3c3097afa838548")
    with CACHE.open("rb") as raw:
        if hashlib.file_digest(raw, "sha256").hexdigest() != PIN:
            raise ValueError("Cached uv environment changed")
        raw.seek(0)
        shutil.copytree(OLD / "wheelhouse/313", WHEELS)
        with tarfile.open(fileobj=raw) as archive:
            hashes = {name: pack(archive, name, cacheid) for name, cacheid in PACKAGES.items()}
    proof = dict(cache=str(CACHE), sha256=PIN, hashes=hashes, wheel_tag=TAG)
    with (HERE / "wheel-proof.json").open("x") as f:
        json.dump(proof, f, indent=2)
    print(proof)
