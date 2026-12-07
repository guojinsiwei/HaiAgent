"""WZ7 entry point for the 66 frozen tasks and their explicitly bounded v8 grant."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
REFERENCE = Path("/data/share/lizh639/sage-v4-v5-learning-step8-20261125")
sys.path.insert(0, str(REFERENCE))
import regression as host
sys.path.insert(0, str(ROOT / "src"))
import sage8
from native_environment import prepare
from sage8.experiment import run_case
from sage8.maintenance import RepairPolicy
from shared_gui import install_action_validation, protect_gui_commands

read = host.BASE_READ
write = host.BASE_WRITE
grant = read(ROOT / "grant.json")
tasks = read(ROOT / "tasks.json")
settings = sage8.Settings(**host.CONFIG["settings"], memory_mode="semantic")
original_append = host.c.append
original_check = host.BASE_STOP
bound = read(host.BASE / "plan.json")["request_reservation_tokens"]
task_concurrency = 8


def check():
    original_check()
    if (ROOT / "USER-STOP").exists() or (ROOT / "HOLD.json").exists():
        raise RuntimeError("v8 stopped")
    account = read(ROOT / "account.json")
    if account["spent"] + account["reserved"] + bound > grant["tokens"] or account["calls"] >= grant["calls"]:
        raise RuntimeError("v8 grant exhausted")


def capped_read(path):
    value = read(path)
    if Path(path) == host.BASE / "plan.json":
        initial = grant["shared_opening"]
        return dict(value, max_total_tokens=initial["spent"] + initial["reserved"] + grant["tokens"],
                    max_total_calls=initial["calls"] + grant["calls"])
    return value


def append(record):
    # parallel.metered calls append while holding the canonical billing lock.
    original_append(record)
    account = read(ROOT / "account.json")
    if record["status"] == "reserved":
        account["calls"] += 1
        account["reserved"] += bound
    elif record["status"] == "settled":
        account["reserved"] -= bound
        account["spent"] += record["tokens"]
    with (ROOT / "billing.jsonl").open("a") as log:
        log.write(json.dumps(record) + "\n")
        log.flush()
        os.fsync(log.fileno())
    write(ROOT / "account.json", account)


def scoped_write(path, value):
    if Path(path) == host.BASE / "HOLD.json":
        path = ROOT / "HOLD.json"
    write(path, value)


def configure():
    host.ROOT = ROOT
    host.wz7_env.ROOT = ROOT
    host.wz7_env.stopped = lambda: any((p / "USER-STOP").exists() for p in (ROOT, host.BASE))
    host.wz7_env.verify_pins()
    host.c.read, host.c.write = capped_read, scoped_write
    host.c.append, host.c.check_stop = append, check
    assert len(tasks) == len({t["id"] for t in tasks}) == 66
    assert sage8.Graph().identity == "c74de777e294755dc8fba35a03a71c128b61f7094af43148f53dfd9ab88db393"
    assert settings.model == "glm-5.3-flash" and settings.memory_mode == "semantic"
    assert grant["tokens"] in (20_000_000, 40_000_000) and grant["calls"] == 66 * 150
    install_action_validation(package="sage8")
    check()


def case_hash(task):
    return hashlib.sha256(json.dumps(task, sort_keys=True).encode()).hexdigest()


def verified_grade(out, task):
    path = out / "grade.json"
    if not path.is_file():
        return False
    grade = read(path)
    cleanup = out / "cleanup-verified.json"
    return (grade.get("task_id") == task["id"] and grade.get("task_sha256") == case_hash(task)
            and grade.get("status") == "graded" and type(grade.get("score")) in (float, int)
            and 0 <= grade["score"] <= 1 and grade.get("cleaned") is True
            and grade.get("wz7_cleanup_verified") is True and cleanup.is_file()
            and read(cleanup).get("removed") is True)


def attempt_for(task):
    parent = ROOT / "test" / task["id"]
    attempts = sorted(parent.glob("attempt-*"))
    official = [out for out in attempts if verified_grade(out, task)]
    if len(official) > 1:
        raise RuntimeError(f"Multiple official attempts for {task['id']}")
    if official:
        return None
    if not attempts:
        return "attempt-001"
    original = parent / "attempt-001"
    proof = ROOT / "boot-recovery.json"
    receipt = read(proof) if proof.is_file() else {}
    if attempts == [original] and receipt.get("task") == task["id"]:
        files = receipt["preserved_files"]
        if (not (original / "events.jsonl").exists() and not (original / "initial.png").exists()
                and all(hashlib.sha256((original / name).read_bytes()).hexdigest() == expected
                        for name, expected in files.items())):
            return "attempt-002"
    raise RuntimeError(f"Existing unfinished attempt for {task['id']}; review before dispatch")


def run_one(i, attempt):
    task = tasks[i]
    if attempt is None or attempt_for(task) != attempt:
        raise RuntimeError("Worker attempt differs from the authorized queue")
    trace = sage8.Trace(ROOT / "test" / task["id"] / attempt)
    def deadline(*_):
        raise TimeoutError("v8 episode deadline")
    signal.signal(signal.SIGALRM, deadline)
    signal.alarm(settings.seconds + 2100)
    def desktop(t):
        try:
            return protect_gui_commands(prepare(host.wz7_env.create_desktop, t, trace.directory))
        except Exception as exc:
            write(trace.directory / "setup-error.json", {"error": type(exc).__name__, "detail": str(exc)[:1000]})
            raise
    try:
        grade = run_case(task, desktop, lambda _: host.client(sage8, "semantic"), trace=trace,
                         settings=settings, graph=sage8.Graph(), repair=RepairPolicy(**host.CONFIG["repair"]),
                         seed=0, split="test", case_version=ROOT.name)
        host.wz7_env.verify_cleanup(trace.directory)
        grade["wz7_cleanup_verified"] = True
        write(trace.directory / "grade.json", grade)
    finally:
        signal.alarm(0)


def coordinate():
    with (ROOT / "dispatch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # Preflight all attempts before dispatching. Children inherit the lock
        # so a successor cannot dispatch while the previous worker is alive.
        queue = [(i, chosen) for i, task in enumerate(tasks) if (chosen := attempt_for(task))]
        check()
        active = {}
        errors = []
        cursor = 0

        def publish():
            write(ROOT / "status.json", dict(
                state="draining" if errors else "running", at=time.time(), task_concurrency=task_concurrency,
                pending=len(queue)-cursor, active=[receipt for _, receipt in active.values()]))

        while active or (not errors and cursor < len(queue)):
            for i, (proc, receipt) in list(active.items()):
                code = proc.poll()
                if code is None:
                    continue
                del active[i]
                out = ROOT / "test" / receipt["task"] / receipt["attempt"]
                if not verified_grade(out, tasks[i]):
                    grade = read(out / "grade.json") if (out / "grade.json").exists() else {}
                    errors.append(f"Task {i} requires review: {grade.get('status')} (exit {code})")

            while not errors and cursor < len(queue) and len(active) < task_concurrency:
                i, attempt = queue[cursor]
                task = tasks[i]
                name = f"{i:03d}.log" if attempt == "attempt-001" else f"{i:03d}-{attempt}.log"
                try:
                    check()
                    with (ROOT / "logs" / name).open("x") as log:
                        proc = subprocess.Popen([sys.executable, "-Bu", __file__, str(i), attempt],
                                                stdout=log, stderr=subprocess.STDOUT, pass_fds=(lock.fileno(),))
                    start = Path(f"/proc/{proc.pid}/stat").read_text().split()[21]
                except (OSError, RuntimeError) as exc:
                    errors.append(f"Dispatch {i}: {exc}")
                    break
                active[i] = (proc, dict(index=i, task=task["id"], pid=proc.pid, attempt=attempt,
                                        start=start, at=time.time()))
                cursor += 1
                publish()
            if active:
                time.sleep(1)
            publish()

        if errors:
            raise RuntimeError("; ".join(errors))
        write(ROOT / "status.json", dict(state="completed", tasks=len(tasks), task_concurrency=task_concurrency,
                                          pending=0, active=[], at=time.time()))


if __name__ == "__main__":
    configure()
    if sys.argv[1:] == ["--check"]:
        print("v8 native adapter, frozen graph, source pins, shared meter and bounded grant verified")
    elif sys.argv[1:] == ["--check-resume"]:
        print(json.dumps([{"index": i, "attempt": chosen} for i, task in enumerate(tasks)
                          if (chosen := attempt_for(task))]))
    elif sys.argv[1:] == ["--check-grant"]:
        shared = capped_read(host.BASE / "plan.json")
        print(json.dumps(dict(tokens=grant["tokens"], calls=grant["calls"], task_concurrency=task_concurrency,
                              shared_opening=grant["shared_opening"], shared_max_total_tokens=shared["max_total_tokens"],
                              account=read(ROOT / "account.json"))))
    elif len(sys.argv) == 3:
        run_one(int(sys.argv[1]), sys.argv[2])
    else:
        try:
            coordinate()
        except Exception as exc:
            write(ROOT / "exit.json", {"state": "blocked", "reason": str(exc), "at": time.time()})
            raise
