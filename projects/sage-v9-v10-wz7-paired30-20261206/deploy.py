"""Deploy signed local wheels to the established WZ7 campaign host."""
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
    r = parent / "sage-v9-v10-wz7-paired30-20261206"
    ref = parent / "sage-v4-v5-learning-step8-20261125"
    v8 = parent / "sage-v8-semantic-frozen66-20261206"
    python = parent / "sage-3.0.3-zhb186-20261120/.venv/bin/python"

    def read(p):
        return json.loads(p.read_bytes())

    def put(p, content):
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists():
            assert p.read_bytes() == content, "Existing deployment file changed: " + str(p)
        else:
            with p.open("xb") as stream:
                stream.write(content)

    def put_json(p, value):
        put(p, json.dumps(value, indent=2).encode() + b"\n")

    def fingerprint(p):
        return sha256(p.read_bytes()).hexdigest()

    r.mkdir(exist_ok=True)
    with (r / "deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        launch = r / "LAUNCHED.json"
        if launch.exists():
            return read(launch)
        assert not (r / "launch-intent.json").exists(), "Existing launch intent; inspect status before dispatch"
        reference = read(ref / "deployment.json")
        base = Path(reference["base"])
        assert not any((base / n).exists() for n in ("USER-STOP", "API-BLOCKED.json", "HOLD.json"))
        assert reference["settings"]["model"] == "glm-5.3-flash" and reference["environment_seed"] == 0
        pins = {k: v for k, v in read(ref / "deployment-pins.json").items()
                if Path(k).is_relative_to(base) or Path(k) in {ref / name for name in
                   ("regression.py", "shared_gui.py", "deployment.json", "matched-plan.json")}}
        for filename, expected in pins.items():
            assert fingerprint(Path(filename)) == expected, "Native pin mismatch: " + filename
        # Cross-check the already deployed v8 task bytes and the independently archived receipt.
        tasks_file = v8 / "tasks.json"
        v8_pins = read(v8 / "deployment-pins.json")
        for p in (tasks_file, v8 / "native_environment.py"):
            assert fingerprint(p) == v8_pins[str(p)]
        original = read(tasks_file)
        task_hashes = [sha256(json.dumps(t, sort_keys=True).encode()).hexdigest() for t in original]
        assert sha256("".join(task_hashes).encode()).hexdigest() == data["frozen_hashes_sha256"]
        by_id = {t["id"]: t for t in original}
        assert len(original) == len(by_id) == 66
        order = sorted(by_id, key=lambda i: (sha256((r.name + "|" + i).encode()).digest(), i))[:30]
        selected = [by_id[i] for i in order]
        put_json(r / "tasks.json", selected)
        put(r / "runner.py", base64.b64decode(data["runner"], validate=True))
        with (base / "billing.lock").open("a") as bill:
            fcntl.flock(bill, fcntl.LOCK_EX)
            opening = read(base / "budget-state.json")
            if not (r / "grant.json").exists():
                put_json(r / "grant.json", dict(tokens=40_000_000, calls=60*158, tasks_per_arm=30,
                          concurrency_per_arm=5, shared_opening={k: opening[k] for k in ("spent", "reserved", "calls")}))
        pins.update({str(p): fingerprint(p) for p in (r / "tasks.json", r / "runner.py", r / "grant.json")})
        manifest = {}
        empty = dict(spent=0, reserved=0, calls=0, unknown=0)
        for arm, bundle in data["arms"].items():
            scope = r / arm
            (scope / "logs").mkdir(parents=True, exist_ok=True)
            assert not (scope / "test").exists()
            wheel = base64.b64decode(bundle["wheel"], validate=True)
            assert sha256(wheel).hexdigest() == bundle["wheel_sha256"]
            put(scope / bundle["name"], wheel)
            arm_pins = dict(pins)
            with ZipFile(BytesIO(wheel)) as z:
                expected_paths = {n for n in z.namelist() if n.startswith("sage" + arm[1:] + "/") and n.endswith(".py")}
                assert expected_paths == bundle["source_modules"].keys()
                for name, digest in bundle["source_modules"].items():
                    content = z.read(name)
                    assert sha256(content).hexdigest() == digest
                    put(scope / "src" / name, content)
                    arm_pins[str(scope / "src" / name)] = digest
            put_json(scope / "deployment-pins.json", arm_pins)
            put_json(scope / "account.json", empty)
            manifest[arm] = dict(wheel=bundle["name"], sha256=bundle["wheel_sha256"],
                                 root=str(scope), cap=5, tasks=30)
        put_json(r / "account.json", empty)
        env = dict(os.environ, PYTHONPATH=str(v8), PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1")
        preflight = {}
        for arm in manifest:
            result = subprocess.run([str(python), "-B", str(r / "runner.py"), "--check", arm],
                                    cwd=r, env=env, text=True, capture_output=True, timeout=60)
            if result.returncode:
                raise RuntimeError(result.stderr[-4500:] + result.stdout[-1500:])
            preflight[arm] = json.loads(result.stdout.splitlines()[-1])
        put_json(r / "launch-intent.json", dict(at=time.time(), runner_sha256=fingerprint(r / "runner.py")))
        with (r / "coordinator.log").open("x") as log:
            child = subprocess.Popen([str(python), "-Bu", str(r / "runner.py")], cwd=r, env=env,
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        stat = Path(f"/proc/{child.pid}/stat").read_text().rsplit(")", 1)[1].split()
        receipt = dict(at=time.time(), root=str(r), pid=child.pid, start=stat[19],
                       manifest_sha256=fingerprint(r / "tasks.json"), task_ids=order, arms=manifest,
                       provider_model=reference["settings"]["model"], grant=read(r / "grant.json"), preflight=preflight)
        put_json(launch, receipt)
        return receipt


if __name__ == "__main__":
    arms = {}
    for arm in ("v9", "v10"):
        project = WORK / ("SAGE_" + arm)
        meta = json.loads((project / "audit/validation.json").read_bytes())
        wheel = (project / "dist" / meta["wheel"]).read_bytes()
        assert sha256(wheel).hexdigest() == meta["wheel_sha256"]
        arms[arm] = dict(name=meta["wheel"], wheel=base64.b64encode(wheel).decode(),
                         wheel_sha256=meta["wheel_sha256"], source_modules=meta["source_modules"])
    previous = json.loads((WORK / "SAGE_v8/runs/wz7-frozen66-20261206/final-results.json").read_bytes())
    data = dict(arms=arms, runner=base64.b64encode((HERE / "runner.py").read_bytes()).decode(),
                frozen_hashes_sha256=sha256("".join(row["task_sha256"] for row in previous["rows"]).encode()).hexdigest())
    remote = inspect.getsource(deploy) + "\nimport json,sys\nprint(json.dumps(deploy(json.load(sys.stdin))))"
    receipt = json.loads(run(remote, json.dumps(data), timeout=180))
    (HERE / "LAUNCHED.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in receipt.items() if k != "task_ids"}))
