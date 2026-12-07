"""One bounded, paired recovery of the zero-call Shopping setup failures."""

import fcntl
from hashlib import sha256
import importlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sage-v8-semantic-frozen66-20261206"))
import runner


ROOT = runner.ROOT
TASK_INDEX = 22
TASK_ID = "7f52cab9-535c-4835-ac8c-391ee64dc930"
RECOVERY = ROOT / "shopping-recovery-20261206"
PYTHON = Path(sys.executable)


def put(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise RuntimeError("Recovery artifact already exists: " + str(path))
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def old_case(arm):
    tasks = runner.read(ROOT / "tasks.json")
    task = tasks[TASK_INDEX]
    assert task["id"] == TASK_ID
    parent = ROOT / arm / "test" / TASK_ID
    original = parent / "attempt-001"
    assert sorted(p.name for p in parent.glob("attempt-*")) == ["attempt-001"]
    grade = runner.read(original / "grade.json")
    result = runner.read(original / "result.json")
    cleanup = runner.read(original / "cleanup-verified.json")
    assert grade["status"] == result["status"] == "setup_error"
    assert grade["task_id"] == task["id"] and grade["task_sha256"] == runner.task_hash(task)
    assert grade["score"] is None and grade["cleaned"] is True
    assert grade["wz7_cleanup_verified"] is True and cleanup["removed"] is True
    assert result["calls"] == result["actions"] == result["tokens"] == 0
    events = (original / "events.jsonl").read_text(encoding="utf-8")
    assert '"event": "request"' not in events and '"event": "dispatch"' not in events
    assert not (original / "initial.png").exists()
    names = ("grade.json", "result.json", "cleanup-verified.json", "events.jsonl")
    return task, {name: sha256((original / name).read_bytes()).hexdigest() for name in names}


def preflight():
    proc = subprocess.run(
        ["curl", "-sS", "-L", "--max-time", "22", "--proxy", "http://127.0.0.1:28791",
         "-w", "\n%{http_code}", "https://shopping.google.com/"],
        capture_output=True, timeout=25, check=True,
    )
    body, _, status = proc.stdout.rpartition(b"\n")
    denied = any(pattern in body.lower() for pattern in
                 (b"our systems have detected unusual traffic", b"verify you are human",
                  b"err_proxy_connection_failed"))
    if status != b"200" or len(body) < 4000 or denied:
        raise RuntimeError("Fresh Shopping website preflight failed")
    return dict(at=time.time(), site="https://shopping.google.com/", http_status=200,
                bytes=len(body), denied=False, model_calls=0)


def worker(arm):
    task, old_hashes = old_case(arm)
    receipt = runner.read(RECOVERY / "intent.json")
    assert receipt["script_sha256"] == sha256(Path(__file__).read_bytes()).hexdigest()
    assert receipt["old_hashes"][arm] == old_hashes
    runner.check_stops()
    method = runner.verify(arm)
    budget_check = runner.configure_meter(arm)
    budget_check()
    runner.host.wz7_env.stopped = runner.native_stopped
    trace = method.Trace(ROOT / arm / "test" / TASK_ID / "attempt-002")
    run_case = importlib.import_module(method.__name__ + ".experiment").run_case
    repair = importlib.import_module(method.__name__ + ".maintenance").RepairPolicy
    settings = method.Settings(**runner.host.CONFIG["settings"])

    def deadline(*_):
        raise TimeoutError("Shopping recovery episode deadline")

    signal.signal(signal.SIGALRM, deadline)
    signal.alarm(settings.seconds + 2100)
    try:
        grade = run_case(task,
                         lambda t: runner.protect_gui_commands(
                             runner.prepare(runner.host.wz7_env.create_desktop, t, trace.directory)),
                         lambda _: runner.host.client(method, arm), trace=trace, settings=settings,
                         graph=method.Graph(), repair=repair(**runner.host.CONFIG["repair"]),
                         seed=0, split="test", case_version=ROOT.name)
        runner.host.wz7_env.verify_cleanup(trace.directory)
        grade["wz7_cleanup_verified"] = True
        runner.write(trace.directory / "grade.json", grade)
    finally:
        signal.alarm(0)


def coordinate():
    with (ROOT / "dispatch.lock").open("a") as dispatch:
        fcntl.flock(dispatch, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with (ROOT / "shopping-recovery.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            runner.check_stops()
            state = runner.read(ROOT / "status.json")
            assert state["state"] == "finished"
            assert all(not state["arms"][arm]["active"] for arm in runner.ARMS)
            old_hashes = {}
            for arm in runner.ARMS:
                finished = [x for x in state["arms"][arm]["completed"] if x["index"] == TASK_INDEX]
                assert len(finished) == 1 and finished[0]["official"] is False
                _, old_hashes[arm] = old_case(arm)
            assert not RECOVERY.exists()
            network = preflight()
            RECOVERY.mkdir()
            put(RECOVERY / "network-preflight.json", network)
            put(RECOVERY / "intent.json", dict(at=time.time(), task=TASK_ID,
                script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(), old_hashes=old_hashes,
                arms=list(runner.ARMS), attempt="attempt-002", budget="original shared grant"))
            children = {}
            for arm in runner.ARMS:
                with (RECOVERY / (arm + ".log")).open("x") as stream:
                    child = subprocess.Popen([str(PYTHON), "-Bu", str(Path(__file__)), "--worker", arm],
                        cwd=ROOT, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                        pass_fds=(dispatch.fileno(), lock.fileno()))
                children[arm] = child
            put(RECOVERY / "launched.json", dict(at=time.time(),
                processes={arm: dict(pid=p.pid, start=runner.process_start(p.pid)) for arm,p in children.items()}))
            results = {}
            for arm, child in children.items():
                code = child.wait()
                path = ROOT / arm / "test" / TASK_ID / "attempt-002"
                grade = runner.read(path / "grade.json") if (path / "grade.json").exists() else {}
                cleanup = runner.read(path / "cleanup-verified.json") if (path / "cleanup-verified.json").exists() else {}
                score = grade.get("score")
                official = (code == 0 and grade.get("status") == "graded"
                    and grade.get("task_id") == TASK_ID
                    and grade.get("task_sha256") == runner.task_hash(runner.read(ROOT / "tasks.json")[TASK_INDEX])
                    and grade.get("cleaned") is True and grade.get("wz7_cleanup_verified") is True
                    and cleanup.get("removed") is True and type(score) in (int, float) and 0 <= score <= 1)
                results[arm] = dict(exit_code=code, official=official,
                                    score=score if official else None, status=grade.get("status"),
                                    cleanup=cleanup.get("removed"))
            put(RECOVERY / "completed.json", dict(at=time.time(), task=TASK_ID, results=results))


if __name__ == "__main__":
    if len(sys.argv) == 1:
        coordinate()
    elif len(sys.argv) == 3 and sys.argv[1] == "--worker" and sys.argv[2] in runner.ARMS:
        worker(sys.argv[2])
    else:
        raise SystemExit("Use no arguments or --worker ARM")
