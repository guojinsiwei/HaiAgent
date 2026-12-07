"""Freeze and launch v4 and VLAAGUI on all 30 original v11 tasks."""
import argparse
import base64
from hashlib import sha256
import inspect
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "SAGE_v6/experiments"))
from server_command import run


def deploy(payload):
    import base64
    import fcntl
    from hashlib import sha256
    import json
    import os
    from pathlib import Path
    import subprocess
    import time

    parent = Path("/data/share/lizh639")
    r = parent / "sage-v11-wz7-matched-baselines30-20261206"
    v11 = parent / "sage-v11-wz7-holdout30-20261206-no-drive"
    ref = parent / "sage-v4-v5-learning-step8-20261125"
    fixed = parent / "frozen-baselines-20261109"
    compatibility = parent / "sage-v8-semantic-frozen66-20261206"
    python = parent / "sage-3.0.3-zhb186-20261120/.venv/bin/python"
    stack = parent / "gemini-gpt-3x5-20261114/gpt-osworld-verified-20261115"
    guard = parent / "server-experiment-patrol-20261110/engineering-web-audit-20261111c/baseline_contract_guard.py"

    def read(p):
        return json.loads(p.read_bytes())

    def put(p, content):
        if p.exists():
            assert p.read_bytes() == content, "Existing file differs: " + str(p)
            return
        with p.open("xb") as stream:
            stream.write(content)

    def put_json(p, data):
        put(p, json.dumps(data, indent=2, sort_keys=True).encode() + b"\n")

    def digest(p):
        return sha256(p.read_bytes()).hexdigest()

    r.mkdir(exist_ok=True)
    with (r / "deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        launch = r / "LAUNCHED.json"
        if launch.exists():
            return read(launch)
        assert not (r / "launch-intent.json").exists()
        base = Path(read(ref / "deployment.json")["base"])
        assert not any((where / flag).exists() for where in (r, base) for flag in
                       ("USER-STOP", "API-BLOCKED.json", "HOLD.json"))
        assert read(v11 / "LAUNCHED.json")["manifest_sha256"] == payload["task_file_sha256"]
        assert digest(v11 / "tasks.json") == payload["task_file_sha256"]
        tasks = read(v11 / "tasks.json")
        assert [task["id"] for task in tasks] == payload["ids"]
        flags = read(v11 / "status.json")
        assert flags["state"] == "finished" and not flags["arms"]["v11"]["active"]
        assert len(flags["arms"]["v11"]["completed"]) == 30
        rows = []
        for completed in sorted(flags["arms"]["v11"]["completed"], key=lambda row: row["index"]):
            task = tasks[completed["index"]]
            case = v11 / "v11/test" / task["id"] / "attempt-001"
            grade = read(case / "grade.json")
            h = sha256(json.dumps(task, sort_keys=True).encode()).hexdigest()
            assert completed["official"] and completed["task"] == task["id"] == grade["task_id"]
            assert grade["task_sha256"] == h and grade["score"] == completed["score"]
            assert grade["status"] == "graded" and grade["wz7_cleanup_verified"]
            rows.append(dict(task=task["id"], task_sha256=h, score=grade["score"],
                             grade_sha256=digest(case / "grade.json")))
        assert len({row["task"] for row in rows}) == 30
        put(r / "tasks.json", (v11 / "tasks.json").read_bytes())
        put_json(r / "v11-scores.json", rows)
        for name, code in payload["files"].items():
            assert name in ("runner.py", "vlaa_wz7.py", "compare.py")
            put(r / name, base64.b64decode(code, validate=True))

        pins = {name: value for name, value in read(v11 / "v11/deployment-pins.json").items()
                if not Path(name).is_relative_to(v11)}
        historical = {name: value for name, value in read(ref / "deployment-pins.json").items()
                      if Path(name).is_relative_to(base / "SAGE/src/sage3")}
        assert len(historical) >= 16
        pins.update(historical)
        for name, want in pins.items():
            assert digest(Path(name)) == want, "Changed shared source: " + name
        for p in (stack / "fixed_verified.py", guard, fixed / "source-lock.json", fixed / "releases/v3/campaign.py"):
            pins[str(p)] = digest(p)
        if not (r / "grant.json").exists():
            with (base / "billing.lock").open("a") as bill:
                fcntl.flock(bill, fcntl.LOCK_EX)
                opening = read(base / "budget-state.json")
                put_json(r / "grant.json", dict(tokens=30_000_000, calls=30*(158+150), tasks_per_arm=30,
                         concurrency_per_arm=5, shared_opening={k: opening[k] for k in ("spent", "reserved", "calls")}))
        for p in (r / "tasks.json", r / "v11-scores.json", r / "grant.json", *(r / n for n in payload["files"])):
            pins[str(p)] = digest(p)
        arms = ("v4", "vlaa_gui")
        for arm in arms:
            (r / arm / "logs").mkdir(parents=True, exist_ok=True)
            assert not (r / arm / "test").exists()
            put_json(r / arm / "deployment-pins.json", pins)
        for scope in (r, *(r / arm for arm in arms)):
            put_json(scope / "account.json", dict(spent=0, reserved=0, calls=0, unknown=0))
        env = dict(os.environ, PYTHONPATH=str(compatibility), PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1")
        preflight = {}
        for arm in arms:
            check = subprocess.run([str(python), "-B", str(r / "runner.py"), "--check", arm], cwd=r, env=env,
                                   text=True, capture_output=True, timeout=95, check=False)
            if check.returncode:
                raise RuntimeError(check.stderr[-3500:] + check.stdout[-1400:])
            preflight[arm] = json.loads(check.stdout.splitlines()[-1])
        receipt = dict(root=str(r), task_sha256=digest(r / "tasks.json"), task_ids=payload["ids"],
                       v11_source=str(v11), grant=read(r / "grant.json"), preflight=preflight)
        put_json(r / "STAGED.json", receipt)
        if not payload["launch"]:
            return receipt
        put_json(r / "launch-intent.json", dict(at=time.time(), runner_sha256=digest(r / "runner.py")))
        with (r / "coordinator.log").open("x") as log:
            child = subprocess.Popen([str(python), "-Bu", str(r / "runner.py")], cwd=r, env=env,
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        stat = Path(f"/proc/{child.pid}/stat").read_text().rsplit(")", 1)[1].split()
        receipt.update(at=time.time(), pid=child.pid, start=stat[19])
        put_json(launch, receipt)
        return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launch", action="store_true")
    args = parser.parse_args()
    verified = json.loads((HERE.parent / "sage-v11-wz7-holdout30-20261206/LAUNCHED.json").read_bytes())
    data = dict(launch=args.launch, ids=verified["task_ids"], task_file_sha256=verified["manifest_sha256"],
                files={name: base64.b64encode((HERE / name).read_bytes()).decode()
                       for name in ("runner.py", "vlaa_wz7.py", "compare.py")})
    code = inspect.getsource(deploy) + "\nimport json,sys\nprint(json.dumps(deploy(json.load(sys.stdin))))"
    result = json.loads(run(code, json.dumps(data), timeout=200))
    (HERE / ("LAUNCHED.json" if "pid" in result else "STAGED.json")).write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "task_ids"}))
