"""Stage a clean R7 tree from surf3's frozen R6.1.1 wave 2 runtime.

Run through stdin with python3 -B - [--repair] [--check]. No job is launched.
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

HOME = Path("/mnt/data3/surf3")
SOURCE = HOME / "delta-r611-wave2-20261216"
TARGET = HOME / "delta-r7-20261216"
SHARED = HOME / "delta2-evo-pilot-20261214"
CAMPAIGN = "9752e6645f39829f5413e120041c42bdaf89f8ab9e2dd065897116d49a337e2e"
TREE = "c777ca8a23df7d6192344b67681df494918e21320e3b772e6fc5f4a7c72984c2"
PATTERNS = (
    "*.py", "*.mjs", "frozen_delta/*.mjs", "delta2_evo/**/*.py",
    "delta2_evo/**/*.mjs", "delta2_evo/**/*.json",
    "delta2_evo/deployment/route.yml", "delta2_evo/deployment/prep.gitconfig",
    "all.json", "app_ready.json", "gym_ready.json", "gym_plan.json",
    "gym_manifest.json", "pilot-exclusions.json", "generation-2.json",
    "history-r6.json", "screen61.json",
)


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def runtime(root):
    files = {}
    for pattern in PATTERNS:
        for path in root.glob(pattern):
            require(path.resolve(strict=True) == path and path.is_file(), f"invalid input {path}")
            files[str(path.relative_to(root))] = path.read_bytes()
    hashes = {k: hashlib.sha256(data).hexdigest() for k, data in files.items()}
    require(digest(hashes) == TREE, "runtime or dataset drift")
    return files, hashes


def main(check_only):
    os.umask(0o077)
    require(SOURCE.resolve(strict=True) == SOURCE, "wrong host or root")
    campaign = json.loads((SOURCE / "campaign.json").read_bytes())
    require(digest(campaign) == CAMPAIGN, "wrong wave 2 campaign")
    files, hashes = runtime(SOURCE)
    solver = {Path(k).name: v for k, v in hashes.items() if k.startswith("frozen_delta/")}
    require(len(solver) == 49 and digest(solver) == campaign["source"], "solver drift")
    links = {}
    for name in ("assets", "projects", "venv"):
        path = SOURCE / name
        require(path.is_symlink() and path.is_dir() and path.resolve(strict=True) == SHARED / name,
                f"wrong shared runtime {name}")
        links[name] = str(SHARED / name)
    require(os.access(SOURCE / "venv/bin/python", os.X_OK) and
            os.access(SOURCE / "assets/node/bin/node", os.X_OK), "missing runtime")
    record = dict(origin=str(SOURCE), campaign=CAMPAIGN, source=campaign["source"],
                  tree=TREE, files=len(files), links=links)
    if check_only:
        print("CHECKED", json.dumps(record))
        return
    require(not os.path.lexists(TARGET), "target already exists")
    with tempfile.TemporaryDirectory(dir=HOME, prefix=".delta-r7-stage-") as name:
        tmp = Path(name)
        for filename, data in files.items():
            out = tmp / filename
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
        for alias, path in links.items():
            (tmp / alias).symlink_to(path, target_is_directory=True)
        (tmp / "logs").mkdir()
        runtime(tmp)
        (tmp / "stage-origin.json").write_text(json.dumps(record, indent=2) + "\n")
        require(not os.path.lexists(TARGET), "target already exists")
        tmp.rename(TARGET)
    print("STAGED", str(TARGET), json.dumps(record))


if __name__ == "__main__":
    require(set(sys.argv[1:]) <= {"--check","--repair"}, "unknown argument")
    if "--repair" in sys.argv:
        TARGET = HOME / "delta-r71-20261216"
    main("--check" in sys.argv)
