"""Run the v11 OSWorld evaluation on WZ7."""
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

ROOT = Path(__file__).resolve().parent
REF = ROOT.parent / "sage-v4-v5-learning-step8-20261125"
sys.path.insert(0, str(REF))
import regression as host
from native_environment import prepare
from shared_gui import install_action_validation, protect_gui_commands

read, write = host.BASE_READ, host.BASE_WRITE
ARMS = ("v11",)
CAP = 5


def task_hash(task):
    return sha256(json.dumps(task, sort_keys=True).encode()).hexdigest()


def verify(arm):
    entry = ROOT / arm
    sys.path.insert(0, str(entry / "src"))
    method = importlib.import_module("sage" + arm[1:])
    host.wz7_env.ROOT = entry
    host.wz7_env.verify_pins()
    assert str(Path(method.__file__).resolve().parent.parent) == str(entry / "src")
    assert method.__version__ == arm[1:] + ".0.0"
    assert method.Graph().identity == "c74de777e294755dc8fba35a03a71c128b61f7094af43148f53dfd9ab88db393"
    assert host.CONFIG["settings"]["model"] == "glm-5.3-flash"
    assert method.Settings(**host.CONFIG["settings"]).memory_mode == "semantic"
    assert host.CONFIG["settings"]["max_actions"] == 50 and host.CONFIG["settings"]["max_calls"] == 150
    tasks = read(ROOT / "tasks.json")
    assert len(tasks) == len({task["id"] for task in tasks}) == 30
    install_action_validation(package=method.__name__)
    return method


def check_stops():
    host.BASE_STOP()
    for flag in ("USER-STOP", "HOLD.json"):
        if (ROOT / flag).exists():
            raise RuntimeError("v11 campaign stopped: " + flag)


def configure_meter(arm):
    grant = read(ROOT / "grant.json")
    scope = ROOT / arm
    base_plan = host.BASE / "plan.json"
    bound = read(base_plan)["request_reservation_tokens"]
    original_append = host.c.append
    opening = grant["shared_opening"]
    assert grant["tokens"] == 20_000_000 and grant["calls"] == 30 * 158
    assert grant["tasks_per_arm"] == 30 and grant["concurrency_per_arm"] == CAP

    def campaign_check():
        check_stops()
        account = read(ROOT / "account.json")
        if account["spent"] + account["reserved"] + bound > grant["tokens"] or account["calls"] >= grant["calls"]:
            raise RuntimeError("v11 campaign budget exhausted")

    def budget_read(path):
        value = read(path)
        if Path(path) == base_plan:
            return dict(value, max_total_tokens=opening["spent"] + opening["reserved"] + grant["tokens"],
                        max_total_calls=opening["calls"] + grant["calls"])
        return value

    def scoped_write(path, value):
        write(ROOT / "HOLD.json" if Path(path) == host.BASE / "HOLD.json" else path, value)

    def append(record):
        assert record["category"].startswith(ROOT.name + "." + arm + ".")
        original_append(record)
        # Original meter serializes these appends under the canonical billing lock.
        with (ROOT / "billing.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        for path in (ROOT / "account.json", scope / "account.json"):
            state = read(path)
            if record["status"] == "reserved":
                state["reserved"] += record["tokens"]
                state["calls"] += 1
            elif record["status"] == "settled":
                state["reserved"] -= bound
                state["spent"] += record["tokens"]
            elif record["status"] == "unknown":
                state["unknown"] += 1
            write(path, state)

    host.ROOT = ROOT
    host.c.read, host.c.write = budget_read, scoped_write
    host.c.append, host.c.check_stop = append, campaign_check
    return campaign_check


def native_stopped():
    return any((root / flag).exists() for root, flag in (
        (ROOT, "USER-STOP"), (host.BASE, "USER-STOP"), (ROOT, "HOLD.json"),
        (host.BASE, "API-BLOCKED.json"), (host.BASE, "HOLD.json")))


def worker(arm, index):
    module = verify(arm)
    check = configure_meter(arm)
    check()
    host.wz7_env.stopped = native_stopped
    task = read(ROOT / "tasks.json")[index]
    trace = module.Trace(ROOT / arm / "test" / task["id"] / "attempt-001")
    run_case = importlib.import_module(module.__name__ + ".experiment").run_case
    repair = importlib.import_module(module.__name__ + ".maintenance").RepairPolicy
    settings = module.Settings(**host.CONFIG["settings"])

    def deadline(*_):
        raise TimeoutError("v11 OSWorld episode deadline")

    signal.signal(signal.SIGALRM, deadline)
    signal.alarm(settings.seconds + 2100)
    try:
        grade = run_case(task, lambda t: protect_gui_commands(prepare(host.wz7_env.create_desktop, t, trace.directory)),
                         lambda _: host.client(module, arm), trace=trace, settings=settings, graph=module.Graph(),
                         repair=repair(**host.CONFIG["repair"]), seed=0, split="test", case_version=ROOT.name)
        host.wz7_env.verify_cleanup(trace.directory)
        grade["wz7_cleanup_verified"] = True
        write(trace.directory / "grade.json", grade)
    finally:
        signal.alarm(0)


def process_start(pid):
    return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]


def coordinate():
    tasks = read(ROOT / "tasks.json")
    with (ROOT / "dispatch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check_stops()
        pending = {arm: 0 for arm in ARMS}
        active = {arm: {} for arm in ARMS}
        finished = {arm: [] for arm in ARMS}
        stop = None

        def publish(state):
            write(ROOT / "status.json", dict(state=state, at=time.time(), stop_reason=stop,
                  arms={a: dict(tasks=30, cap=CAP, pending=30-pending[a],
                                active=[meta for _, meta in active[a].values()], completed=finished[a]) for a in ARMS}))

        while True:
            for arm in ARMS:
                for i, (proc, meta) in list(active[arm].items()):
                    if proc.poll() is None:
                        continue
                    path = ROOT / arm / "test" / meta["task"] / "attempt-001"
                    grade_file = path / "grade.json"
                    grade = read(grade_file) if grade_file.exists() else {}
                    score = grade.get("score")
                    official = (proc.returncode == 0 and grade.get("status") == "graded"
                                and grade.get("task_id") == tasks[i]["id"]
                                and grade.get("task_sha256") == task_hash(tasks[i])
                                and grade.get("cleaned") is True and grade.get("wz7_cleanup_verified") is True
                                and type(score) in (float, int) and 0 <= score <= 1
                                and read(path / "cleanup-verified.json").get("removed") is True)
                    finished[arm].append(dict(index=i, task=meta["task"], official=official,
                                              score=score if official else None, status=grade.get("status", "missing_grade"),
                                              episode_status=grade.get("episode_status"), exit_code=proc.returncode))
                    del active[arm][i]
                    if not official and grade.get("wz7_cleanup_verified") is not True:
                        stop = "A worker exited without its native cleanup receipt"
            if not stop:
                try:
                    check_stops()
                    grant = read(ROOT / "grant.json")
                    ledger = read(ROOT / "account.json")
                    if ledger["spent"] + read(host.BASE / "plan.json")["request_reservation_tokens"] > grant["tokens"]:
                        raise RuntimeError("v11 campaign budget exhausted")
                    for arm in ARMS:
                        while pending[arm] < 30 and len(active[arm]) < CAP:
                            i = pending[arm]
                            out = ROOT / arm / "test" / tasks[i]["id"]
                            if out.exists():
                                raise RuntimeError("An earlier attempt already exists")
                            with (ROOT / arm / "logs" / f"{i:03d}.log").open("x") as log:
                                p = subprocess.Popen([sys.executable, "-Bu", __file__, arm, str(i)],
                                    cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log,
                                    stderr=subprocess.STDOUT, pass_fds=(lock.fileno(),))
                            active[arm][i] = (p, dict(index=i, task=tasks[i]["id"], pid=p.pid, start=process_start(p.pid)))
                            pending[arm] += 1
                except (OSError, RuntimeError) as exc:
                    stop = str(exc)
            if not any(active.values()) and (stop or all(i == 30 for i in pending.values())):
                publish("held" if stop else "finished")
                break
            publish("draining" if stop else "running")
            time.sleep(2)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "--check":
        method = verify(args[1])
        print(json.dumps(dict(version=method.__version__, graph=method.Graph().identity, tasks=30, cap=CAP)))
    elif len(args) == 2 and args[0] in ARMS:
        worker(args[0], int(args[1]))
    elif not args:
        coordinate()
    else:
        raise SystemExit("Use --check ARM, ARM INDEX, or no arguments")
