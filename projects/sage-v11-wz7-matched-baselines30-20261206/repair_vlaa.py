"""Recover only verified, settled attempts interrupted by the outer scoring guard."""
from hashlib import sha256
import fcntl
import json
from pathlib import Path
import subprocess
import sys
import time

import runner
import vlaa_wz7

ROOT = runner.ROOT
ARM = "vlaa_gui"
WORK = ROOT / "scoring-recovery"
PREFIX = "native_protocol_or_engineering_stop: "


def stopped_reason(native, error):
    message = str(error)
    if not message.startswith(PREFIX):
        return None
    reason = message.removeprefix(PREFIX)
    if not reason.startswith("unsupported GUI action after bounded repair:"):
        return None
    if native.classify_stop({"engineering_stop": True}, reason) is None:
        return reason
    return None


def eligibility(native, row, task):
    if row["official"] or row["status"] != "engineering_failure":
        return False
    prior = ROOT / ARM / "test" / task["id"] / "attempt-001"
    grade = runner.read(prior / "grade.json")
    result = runner.read(prior / "result.json")
    assert grade["task_sha256"] == runner.task_hash(task) and grade["task_id"] == task["id"]
    if not grade["wz7_cleanup_verified"] or not runner.read(prior / "cleanup-verified.json")["removed"]:
        return False
    if not stopped_reason(native, (result.get("error") or "").removeprefix("RuntimeError: ")):
        return False
    events = [json.loads(line) for line in (prior / "events.jsonl").read_bytes().splitlines()]
    requests = {e["number"] for e in events if e["event"] == "request"}
    replies = {e["number"] for e in events if e["event"] == "reply"}
    return bool(requests) and requests == replies and len(requests) == result["model_requests"]


def worker(index):
    native = runner.verify(ARM)
    tasks = runner.read(ROOT / "tasks.json")
    task = tasks[index]
    plan = runner.read(WORK / "intent.json")
    assert sha256(Path(__file__).read_bytes()).hexdigest() == plan["script_sha256"]
    row = next(r for r in runner.read(ROOT / "status.json")["arms"][ARM]["completed"] if r["index"] == index)
    assert eligibility(native, row, task)
    parent = ROOT / ARM / "test" / task["id"]
    assert not (parent / "attempt-002").exists()
    runner.configure_meter(ARM)()
    runner.host.wz7_env.stopped = runner.native_stopped
    original = vlaa_wz7.make_agent

    def make_agent(native, task, out, client):
        agent = original(native, task, out, client)
        guarded_predict = agent.predict

        def predict(*args, **kwargs):
            try:
                return guarded_predict(*args, **kwargs)
            except RuntimeError as exc:
                reason = stopped_reason(native, exc)
                if reason is None or str(agent.stopped) != reason:
                    raise
                client.record("official_score_after_model_rejection", reason=reason)
                return "", ["FAIL"], {"engineering_stop": True}

        agent.predict = predict
        return agent

    vlaa_wz7.make_agent = make_agent
    vlaa_wz7.run_case(native, task, parent / "attempt-002", host=runner.host,
                     prepare=runner.prepare, protect=runner.protect_gui_commands, stopped=runner.native_stopped)


def coordinate():
    with (ROOT / "dispatch.lock").open("a") as lock:
        deadline = time.monotonic() + 6 * 3600
        while True:
            runner.check_stops()
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("Timed out while waiting for baseline workers to drain")
                time.sleep(5)
        status = runner.read(ROOT / "status.json")
        assert status["state"] == "finished" and not any(a["active"] for a in status["arms"].values())
        account = runner.read(ROOT / "account.json")
        assert account["reserved"] == account["unknown"] == 0
        tasks = runner.read(ROOT / "tasks.json")
        native = runner.verify(ARM)
        pending = [row["index"] for row in status["arms"][ARM]["completed"] if eligibility(native, row, tasks[row["index"]])]
        assert not WORK.exists()
        WORK.mkdir()
        runner.write(WORK / "intent.json", dict(at=time.time(), indices=pending,
                     script_sha256=sha256(Path(__file__).read_bytes()).hexdigest()))
        active, finished = {}, []
        while pending or active:
            runner.check_stops()
            while pending and len(active) < 5:
                index = pending.pop(0)
                with (WORK / f"{index:03d}.log").open("x") as log:
                    proc = subprocess.Popen([sys.executable, "-Bu", __file__, str(index)],
                        cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                        pass_fds=(lock.fileno(),))
                active[index] = (proc, runner.process_start(proc.pid))
            for index, (proc, _) in list(active.items()):
                code = proc.poll()
                if code is None:
                    continue
                task = tasks[index]
                path = ROOT / ARM / "test" / task["id"] / "attempt-002"
                grade = runner.read(path / "grade.json") if (path / "grade.json").is_file() else {}
                score = grade.get("score")
                official = (code == 0 and grade.get("status") == "graded"
                            and grade.get("task_id") == task["id"] and grade.get("task_sha256") == runner.task_hash(task)
                            and grade.get("cleaned") and grade.get("wz7_cleanup_verified")
                            and type(score) in (int, float) and 0 <= score <= 1
                            and runner.read(path / "cleanup-verified.json")["removed"])
                finished.append(dict(index=index, task=task["id"], attempt="attempt-002", status=grade.get("status"),
                                     official=bool(official), score=score if official else None, exit_code=code))
                del active[index]
            runner.write(WORK / "progress.json", dict(pending=pending, completed=finished,
                         active=[dict(index=i, pid=p.pid, start=s) for i, (p, s) in active.items()]))
            if pending or active:
                time.sleep(2)
        runner.write(WORK / "completed.json", dict(at=time.time(), completed=finished))
        from compare_recovered import snapshot
        runner.write(ROOT / "FINAL-COMPARISON.json", snapshot(ROOT))


if __name__ == "__main__":
    if len(sys.argv) == 2:
        worker(int(sys.argv[1]))
    else:
        coordinate()
