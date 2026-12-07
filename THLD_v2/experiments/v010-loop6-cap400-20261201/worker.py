import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BENCH = Path(os.environ["THLD_BENCH_ROOT"])
PYTHON = ROOT / "venv/bin/python"
PREFLIGHT = "preflight-v2"


def run(task, offline):
    job = (PREFLIGHT + "-" if offline else "thld-v2-") + task
    output = ROOT / (PREFLIGHT if offline else "jobs")
    agent = "agents:Offline" if offline else "agents:THLDv2"
    command = [
        str(PYTHON), str(ROOT / "entry_harbor.py"), "run", "-p",
        str(BENCH / "dependencies/official/tasks" / task), "-a", agent,
        "--env", "docker", "-n", "1", "-k", "1", "-r", "0",
        "--verifier-timeout-multiplier", "1", "--job-name", job, "-o", str(output),
    ]
    env = dict(os.environ, PAIRED_TASK=task, PAIRED_ATTEMPT_ID=job)
    if not offline:
        env["SCORE_SNAPSHOT_ACCEPTANCE"] = "1"
    with (ROOT / f"{job}.log").open("x") as log:
        result = subprocess.run(command, cwd=ROOT, env=env, stdout=log, stderr=log)
    reports = list((output / job).glob("*/verifier/ctrf.json"))
    if len(reports) != 1:
        raise RuntimeError(f"{job}: official report missing, exit={result.returncode}")
    report = json.loads(reports[0].read_text())["results"]
    if report["summary"]["tests"] <= 0 or len(report["tests"]) != report["summary"]["tests"]:
        raise RuntimeError("incomplete official report")
    trial = reports[0].parents[1]
    native = json.loads((trial / "result.json").read_text())
    if native.get("exception_info"):
        raise RuntimeError(f"{job}: native exception")
    return {"task": task, "trial": str(trial), "reward": (trial / "verifier/reward.txt").read_text().strip(), "tests": report["summary"]}


def save_state(task, **fields):
    path = ROOT / "state" / f"{task}.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"task": task, "time": time.time(), **fields}, indent=2))
    temporary.replace(path)


def prepare(task, spec):
    import hashlib
    import tomllib

    sys.path.append(str(BENCH))
    from image_readiness import ensure

    for name, digest in spec["task_pins"].items():
        assert hashlib.sha256((BENCH / "dependencies/official/tasks" / task / name).read_bytes()).hexdigest() == digest
    try:
        ensure(task)
    except RuntimeError as error:
        if "identity" not in str(error).lower():
            raise
    config = tomllib.loads((BENCH / "dependencies/official/tasks" / task / "task.toml").read_text())
    image = config.get("environment", {}).get("docker_image")
    if image:
        document = json.loads(subprocess.check_output(["docker", "image", "inspect", image]))[0]
        cfg = document["Config"]
        content = {
            "rootfs": document["RootFS"], "arch": document["Architecture"], "os": document["Os"],
            "config": {key: cfg.get(key) for key in ("Cmd", "Entrypoint", "Env", "WorkingDir", "User", "Volumes", "ExposedPorts", "Healthcheck")},
        }
        if content["config"]["User"] == "":
            content["config"]["User"] = None
        fingerprint = hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()
        expected = json.loads(Path(spec["image_check"]).read_text())["signature"]["images"]["main"]
        assert expected == [fingerprint], "task image filesystem/config differs from historical environment"
    save_state(task, phase="preflight")
    preflight = run(task, True)
    from preflight_guard import check_dependencies

    check_dependencies(task, preflight["trial"])
    proof = json.loads((Path(preflight["trial"]) / "effective-agent-timeout.json").read_text())
    assert proof["timeout_sec"] == 7500
    return preflight


if __name__ == "__main__":
    task = sys.argv[1]
    key = json.load(sys.stdin)["key"]
    spec = next(item for item in json.loads((ROOT / "ready.json").read_text())["tasks"] if item["task"] == task)
    (ROOT / "state" / f"{task}.started").open("x").write(str(time.time()))
    try:
        save_state(task, phase="preparing_environment")
        preflight = prepare(task, spec)
        save_state(task, phase="solving", preflight=preflight)
        os.environ["THLD_MODEL_KEY"] = key
        result = run(task, False)
        save_state(task, phase="finished", **{name: value for name, value in result.items() if name != "task"})
    except Exception as error:
        save_state(task, phase="finished", engineering_failure=str(error).replace(key, "[redacted]"))
        raise
