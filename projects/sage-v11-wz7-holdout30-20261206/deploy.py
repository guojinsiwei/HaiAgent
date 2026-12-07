"""Stage the v11 wheel and start one campaign under the existing WZ7 meter."""
import argparse
import base64
from hashlib import sha256
import inspect
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]
sys.path.insert(0, str(WORK / "SAGE_v6/experiments"))
from server_command import run


def deploy(data):
    import base64
    from collections import defaultdict
    import fcntl
    from hashlib import sha256
    from io import BytesIO
    import json
    import os
    from pathlib import Path
    import subprocess
    import time
    from zipfile import ZipFile

    parent = Path("/data/share/lizh639")
    selection_seed = "sage-v11-wz7-holdout30-20261206"
    root = parent / (selection_seed + "-no-drive")
    ref = parent / "sage-v4-v5-learning-step8-20261125"
    old = parent / "sage-v9-v10-wz7-paired30-20261206"
    v8 = parent / "sage-v8-semantic-frozen66-20261206"
    split = parent / "frozen-baselines-20261109/splits/osworld_verified"
    python = parent / "sage-3.0.3-zhb186-20261120/.venv/bin/python"

    def read(path):
        return json.loads(path.read_bytes())

    def put(path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            assert path.read_bytes() == content, "Existing file changed: " + str(path)
        else:
            with path.open("xb") as stream:
                stream.write(content)

    def put_json(path, value):
        put(path, json.dumps(value, indent=2).encode() + b"\n")

    def digest(path):
        return sha256(path.read_bytes()).hexdigest()

    root.mkdir(exist_ok=True)
    with (root / "deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        launch = root / "LAUNCHED.json"
        stage = root / "STAGED.json"
        if launch.exists():
            return read(launch)
        assert not (root / "launch-intent.json").exists(), "Inspect existing launch intent before dispatch"
        reference = read(ref / "deployment.json")
        base = Path(reference["base"])
        assert not any((folder / flag).exists() for folder in (root, base)
                       for flag in ("USER-STOP", "HOLD.json", "API-BLOCKED.json"))
        assert read(old / "status.json")["state"] == "finished"
        assert read(old / "account.json")["reserved"] == 0
        assert all((old / (site + "-recovery-20261206") / "completed.json").is_file()
                   for site in ("scholar", "shopping"))
        assert reference["settings"]["model"] == "glm-5.3-flash" and reference["environment_seed"] == 0
        pins = {k: v for k, v in read(ref / "deployment-pins.json").items()
                if Path(k).is_relative_to(base) or Path(k) in {ref / name for name in
                   ("regression.py", "shared_gui.py", "deployment.json", "matched-plan.json")}}
        frozen = (v8 / "native_environment.py", v8 / "tasks.json")
        pins.update({str(p): read(v8 / "deployment-pins.json")[str(p)] for p in frozen})
        for name, expected in pins.items():
            assert digest(Path(name)) == expected, "Native pin mismatch: " + name

        plan = read(ref / "matched-plan.json")
        manifest_path = split / "manifest.json"
        assert digest(manifest_path) == plan["original_manifest_sha256"]
        manifest = read(manifest_path)
        audited = {row["id"] for row in read(v8 / "tasks.json")}
        audited.update(read(old / "LAUNCHED.json")["task_ids"])
        excluded = set(plan["train"] + plan["validation"] + plan["test"]) | audited
        # Reject exact instruction-group matches to excluded cases as well.
        groups = {row["group"] for row in manifest["tasks"] if row["id"] in excluded}
        pool = defaultdict(list)
        drive_wait = []
        drive_policy = base / "USER-SKIP-GOOGLE-DRIVE.json"
        assert drive_policy.is_file()
        pins[str(drive_policy)] = digest(drive_policy)
        for row in manifest["tasks"]:
            if row["split"] == "test" and row["id"] not in excluded and row["group"] not in groups:
                path = (split / row["path"]).resolve()
                assert path.is_relative_to(split) and digest(path) == row["sha256"]
                task = read(path)
                assert task["id"] == row["id"]
                if any(c.get("type") == "googledrive" for c in task.get("config", [])):
                    drive_wait.append(row["id"])
                    continue
                pool[row["stratum"]].append((row, task))
        total = sum(map(len, pool.values()))
        size = 30
        assert total >= size
        quota = {label: size * len(rows) // total for label, rows in pool.items()}
        remainder_order = sorted(pool, key=lambda label: (-(size * len(pool[label]) % total), label))
        for label in remainder_order[:size - sum(quota.values())]:
            quota[label] += 1

        def order(item):
            row, _ = item
            return sha256((selection_seed + "|" + row["id"]).encode()).hexdigest(), row["id"]

        chosen = sorted([row for label, rows in pool.items()
                         for row in sorted(rows, key=order)[:quota[label]]], key=order)
        selected = [task for _, task in chosen]
        assert len(selected) == len({t["id"] for t in selected}) == size
        put_json(root / "tasks.json", selected)
        put(root / "runner.py", base64.b64decode(data["runner"], validate=True))
        if not (root / "grant.json").exists():
            with (base / "billing.lock").open("a") as bill:
                fcntl.flock(bill, fcntl.LOCK_EX)
                opening = read(base / "budget-state.json")
                put_json(root / "grant.json", dict(tokens=20_000_000, calls=size * 158, tasks_per_arm=size,
                         concurrency_per_arm=5, shared_opening={k: opening[k] for k in ("spent", "reserved", "calls")}))
        pins.update({str(p): digest(p) for p in (manifest_path, root / "tasks.json", root / "runner.py", root / "grant.json")})
        scope = root / "v11"
        (scope / "logs").mkdir(parents=True, exist_ok=True)
        assert not (scope / "test").exists()
        wheel = base64.b64decode(data["wheel"], validate=True)
        assert sha256(wheel).hexdigest() == data["wheel_sha256"]
        put(scope / data["name"], wheel)
        with ZipFile(BytesIO(wheel)) as z:
            assert {n for n in z.namelist() if n.startswith("sage11/") and n.endswith(".py")} == data["source_modules"].keys()
            for name, expected in data["source_modules"].items():
                assert name.startswith("sage11/") and Path(name).parent == Path("sage11")
                content = z.read(name)
                assert sha256(content).hexdigest() == expected
                path = scope / "src" / name
                put(path, content)
                pins[str(path)] = expected
        put_json(scope / "deployment-pins.json", pins)
        for folder in (root, scope):
            put_json(folder / "account.json", dict(spent=0, reserved=0, calls=0, unknown=0))
        env = dict(os.environ, PYTHONPATH=str(v8), PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1")
        check = subprocess.run([str(python), "-B", str(root / "runner.py"), "--check", "v11"], cwd=root,
                               env=env, text=True, capture_output=True, timeout=40, check=False)
        if check.returncode:
            raise RuntimeError(check.stderr[-3500:] + check.stdout[-1200:])
        receipt = dict(root=str(root), manifest_sha256=digest(root / "tasks.json"), task_ids=[t["id"] for t in selected],
                       selection=dict(pool=total, strata={k: quota[k] for k in sorted(quota)}, excluded_ids=len(excluded),
                                      drive_wait=drive_wait,
                                      profiles=[dict(id=row["id"], stratum=row["stratum"], source_sha256=row["sha256"],
                                                     setup=[c.get("type") for c in t.get("config", [])])
                                                for row, t in chosen]),
                       wheel=data["name"], wheel_sha256=data["wheel_sha256"], model=reference["settings"]["model"],
                       grant=read(root / "grant.json"), preflight=json.loads(check.stdout.splitlines()[-1]))
        put_json(stage, receipt)
        if not data["launch"]:
            return receipt
        with (root / "dispatch.lock").open("a") as dispatch:
            fcntl.flock(dispatch, fcntl.LOCK_EX | fcntl.LOCK_NB)
        put_json(root / "launch-intent.json", dict(at=time.time(), runner_sha256=digest(root / "runner.py")))
        with (root / "coordinator.log").open("x") as log:
            child = subprocess.Popen([str(python), "-Bu", str(root / "runner.py")], cwd=root, env=env,
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        stat = Path(f"/proc/{child.pid}/stat").read_text().rsplit(")", 1)[1].split()
        receipt.update(at=time.time(), pid=child.pid, start=stat[19])
        put_json(launch, receipt)
        return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launch", action="store_true")
    args = parser.parse_args()
    project = WORK / "SAGE_v11"
    meta = json.loads((project / "audit/validation.json").read_bytes())
    wheel = (project / "dist" / meta["wheel"]).read_bytes()
    assert sha256(wheel).hexdigest() == meta["wheel_sha256"]
    data = dict(launch=args.launch, name=meta["wheel"], wheel=base64.b64encode(wheel).decode(),
                wheel_sha256=meta["wheel_sha256"], source_modules=meta["source_modules"],
                runner=base64.b64encode((HERE / "runner.py").read_bytes()).decode())
    remote = inspect.getsource(deploy) + "\nimport json,sys\nprint(json.dumps(deploy(json.load(sys.stdin))))"
    receipt = json.loads(run(remote, json.dumps(data), timeout=85))
    (HERE / ("LAUNCHED.json" if "pid" in receipt else "STAGED.json")).write_text(
        json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in receipt.items() if k not in ("task_ids", "selection")}))
    print(json.dumps({k: v for k, v in receipt["selection"].items() if k != "profiles"}))
