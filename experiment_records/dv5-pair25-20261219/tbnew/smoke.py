"""Offline empty-workspace check of the five TB2.1 tasks."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import hashlib
import tempfile
import traceback

from tbnew.adapter import HERE, ADAPTER_SHA, _tb, catalog, evaluate


def save(path, value):
    with path.open("x") as f:
        json.dump(value, f, indent=2)


def run(base, row):
    trial = base / row["task"]
    audit = trial / "audit"
    audit.mkdir(parents=True)
    versions = []

    def probe(spec):
        args = spec["dockerArgs"]
        _tb.require(args[args.index("--network") + 1] == "none", "unexpected network")
        _tb.require(not any(s in str(args) for s in ("/tests", "/wheels", "/usr/local", "/logs")),
                    "unexpected verifier mount")
        version = _tb.docker("run", "--rm", "--pull=never", *args,
                             *_tb.bind((Path.cwd() / "assets/node").resolve(), "/opt/node"),
                             spec["image"], "bash", "-ec",
                             'test "$(id -u)" != 0; test -s EVO_TASK.md; test -w /app; '
                             'test ! -e /tests; /opt/node/bin/node --version')
        versions.append(version.decode().strip())
        return True

    try:
        result = evaluate(row, dict(task=row["id"], experiment="offline", benchmark="tb21"),
                          audit, trial / "scratch", probe)
        tests = result["tests"]
        _tb.require(result["score"] == 0 and tests["failed"] > 0 and len(versions) == 1,
                    "unexpected empty score or solver count")
        detail = dict(row=row, result=result, node=versions[0], directory=str(trial))
        save(trial / "smoke.json", detail)
        print(row["id"], "passed preflight", tests, flush=True)
        return detail
    except Exception:
        (trial / "error.log").write_text(traceback.format_exc())
        print(row["id"], traceback.format_exc().splitlines()[-1], flush=True)
        return None


if __name__ == "__main__":
    base = Path(tempfile.mkdtemp(prefix="smoke-", dir=HERE))
    print(base, flush=True)
    rows = catalog("tb21")
    _tb.require(len(rows) == len({r["id"] for r in rows}) == 5, "wrong task count")
    with ThreadPoolExecutor(max_workers=2) as workers:
        outcomes = list(workers.map(lambda r: run(base, r), rows))
    _tb.require(all(outcomes) and rows == catalog("tb21"), "preflight failed")
    digest = hashlib.sha256((HERE / "adapter.py").read_bytes()).hexdigest()
    save(HERE / "preflight.json", dict(rows=outcomes, model_requests=0, adapter=digest,
                                       original_adapter=ADAPTER_SHA))
    save(HERE / "rows.json", rows)
    _tb.require(catalog("tb21") == rows, "catalog changed after preflight")
