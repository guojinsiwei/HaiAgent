"""Recreate the six-task transfer archive from the official checkout and pin file."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / "tmp" / "SWE-bench_Pro-os"
COMMIT = "66f92766bba642462d4bbe5479e83f91f9211862"


def git(*args):
    return subprocess.check_output(["git", "-C", str(SOURCE), *args])


def pack():
    manifest = json.loads((HERE / "pro-files.json").read_text())
    sums = git("show", COMMIT + ":v2/SHA256SUMS").decode().splitlines()
    official = {k.removeprefix("./"): digest for digest, k in (l.split(None, 1) for l in sums)}
    if len(manifest) != 6:
        raise RuntimeError("unexpected sample size")
    payloads = {}
    for task, files in manifest.items():
        for filename, digest in files.items():
            name = f"tasks/{task}/{filename}"
            content = git("show", COMMIT + ":v2/" + name)
            if hashlib.sha256(content).hexdigest() != digest or official[name] != digest:
                raise RuntimeError("official checksum mismatch " + name)
            payloads[name] = content
    with tarfile.open(HERE / "pro-v2.tar.gz", "w:gz") as archive:
        for name, content in payloads.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            info.mode = 0o755 if name.endswith(".sh") else 0o644
            archive.addfile(info, io.BytesIO(content))


if __name__ == "__main__":
    pack()
