"""Rebuild the fresh SWE-bench Pro V2 subset from the same Git objects as the Dec 17 run."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SOURCE = ROOT / "tmp" / "SWE-bench_Pro-os"
SWE = ROOT / "Delta_Evo" / "five" / "swe"
SNAPSHOT = ROOT / "experiment_records/v3-five25-sol-20261218/snapshot.json"
COMMIT = "66f92766bba642462d4bbe5479e83f91f9211862"
PREFIXES = ["1af602b","305e7c9","70248f2","5270836","85b867f"]
HARNESS = {
    "adapter_pro.py": "d607d9f03966909724ebda4e9cdb2bef3bf080b0fdf7936245e0895e75f5d32a",
    "adapter_swe.py": "f80642caf4c3cbf45a64c9b966a1c31c46d31d8db090f866c305e11c28bcde47",
    "smoke_swe.py": "3fd9410a00fbc1974eed0d57465894ecff8712186581769959d1801b1809d1e5",
}


def git(*args):
    return subprocess.check_output(["git", "-C", str(SOURCE), *args])


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pack():
    excluded = [r["task"] for r in json.loads(SNAPSHOT.read_bytes())["rows"]
                if r["benchmark"] == "swepro"]
    excluded += [row["id"].split(":",1)[1] for row in json.loads((ROOT / "experiment_records/dr-five25-20261219/snapshot.json").read_bytes())["rows"] if row['benchmark']=='swepro' and row['arm']=='delta']
    ids = git("ls-tree", "--name-only", COMMIT + ":v2/tasks").decode().splitlines()
    sums = git("show", COMMIT + ":v2/SHA256SUMS")
    official = {k.removeprefix("./"): d for d, k in
                (line.split(None, 1) for line in sums.decode().splitlines())}
    previous = json.loads((SWE / "pro-files.json").read_text())
    files = list(next(iter(previous.values())))
    payloads, manifest = {}, {}
    for prefix in PREFIXES:
        task, = (i for i in ids if "-" + prefix in i)
        manifest[task] = {}
        for filename in files:
            name = f"tasks/{task}/{filename}"
            content = git("show", COMMIT + ":v2/" + name)
            if sha(content) != official[name]:
                raise RuntimeError("official checksum mismatch " + name)
            manifest[task][filename] = sha(content)
            payloads[name] = content
    if len(set(excluded)) != 10 or set(excluded) & manifest.keys() or len(manifest) != 5:
        raise RuntimeError("sample size or exclusion failure")
    for name, digest in HARNESS.items():
        payloads[name] = (SWE / name).read_bytes()
        if sha(payloads[name]) != digest:
            raise RuntimeError("harness drift " + name)
    release = dict(commit=COMMIT, sha256sums=sha(sums), harness=HARNESS,
                   excluded=excluded, snapshot_sha256=sha(SNAPSHOT.read_bytes()))
    for filename, data in (("pro-files.json", manifest), ("release.json", release)):
        payloads[filename] = (json.dumps(data, indent=2) + "\n").encode()
        (HERE / filename).write_bytes(payloads[filename])
    with tarfile.open(HERE / "pro-v2.tar.gz", "w:gz") as archive:
        for name, content in payloads.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            info.mode = 0o755 if name.endswith(".sh") else 0o644
            archive.addfile(info, io.BytesIO(content))
    print(len(manifest), "tasks", len(files), "files per task", "0 repeats", COMMIT)


if __name__ == "__main__":
    pack()
