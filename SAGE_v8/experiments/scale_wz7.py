"""Switch the authorized WZ7 v8 campaign from serial dispatch to eight workers."""
import base64
import json
from pathlib import Path
import sys

WORK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(WORK / "SAGE_v6/experiments"))
from server_command import run

HANDOVER = r'''
import fcntl, hashlib, json, os, signal, subprocess, time
from pathlib import Path

r = Path("/data/share/lizh639/sage-v8-semantic-frozen66-20261206")
t = Path(__file__).resolve().parent
entry = r / "wz7_frozen.py"
pins_file = r / "deployment-pins.json"
base = r.parent / "sage-frozen-extension30-20261125"

def read(path):
    return json.loads(path.read_bytes())

def digest(data):
    return hashlib.sha256(data).hexdigest()

def replace(path, data):
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    with temp.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)

def record(path, value):
    replace(path, json.dumps(value, indent=2).encode())

def stage(state, **fields):
    record(t / "state.json", dict(state=state, at=time.time(), **fields))

def check_stops():
    for root in (r, base):
        for name in ("USER-STOP", "HOLD.json", "API-BLOCKED.json"):
            if (root / name).exists():
                raise RuntimeError(f"Existing stop: {root.name}/{name}")
    if (r / "exit.json").exists():
        raise RuntimeError("Existing campaign failure")

change = read(t / "change.json")
previous_launch = change["previous_launch"]
launch_file = r / change["launch_file"]

def retire_coordinator():
    old = read(r / previous_launch)
    proc = Path("/proc") / str(old["pid"])
    try:
        pidfd = os.pidfd_open(old["pid"])
    except ProcessLookupError:
        return
    try:
        stamp = (proc / "stat").read_text().rsplit(")", 1)[1].split()[19]
        argv = (proc / "cmdline").read_bytes().split(b"\0")
        if stamp != old["start"] or argv[1:] != [b"-Bu", os.fsencode(entry), b""]:
            return
        # Signal the coordinator alone. The existing worker retains the
        # inherited dispatch lock across the coordinator's exit.
        signal.pidfd_send_signal(pidfd, signal.SIGTERM)
    except (FileNotFoundError, ProcessLookupError):
        pass
    finally:
        os.close(pidfd)

def activate():
    with (r / "deploy.lock").open("a") as deploy, (r / "dispatch.lock").open("a") as dispatch:
        fcntl.flock(deploy, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if launch_file.exists():
            raise RuntimeError("This change already has a launch receipt")
        check_stops()
        old_pins = pins_file.read_bytes()
        pins = json.loads(old_pins)
        for name, sha in pins.items():
            assert digest(Path(name).read_bytes()) == sha, f"Pin mismatch: {name}"
        old = entry.read_bytes()
        patch = (t / "next-entry.py").read_bytes()
        compile(patch, str(entry), "exec")
        assert b"task_concurrency = 8" in patch
        grant_path = r / "grant.json"
        old_grant = grant_path.read_bytes()
        grant = json.loads(old_grant)
        assert grant["tokens"] == change["from_tokens"]
        next_grant = dict(grant, tokens=change["target_tokens"])
        for name, data in (("previous-entry.py", old), ("previous-pins.json", old_pins),
                           ("previous-grant.json", old_grant)):
            backup = t / name
            assert not backup.exists() or backup.read_bytes() == data
            if not backup.exists():
                replace(backup, data)

        before = read(r / "status.json")
        stage("draining", previous_status=before, requested_concurrency=8, token_limit=next_grant["tokens"])
        retire_coordinator()
        deadline = time.monotonic() + 9600
        while True:
            try:
                fcntl.flock(dispatch, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise TimeoutError("Original v8 worker still owns dispatch lock")
                time.sleep(2)
        check_stops()

        py = r.parent / "sage-3.0.3-zhb186-20261120/.venv/bin/python"
        env = dict(os.environ, PYTHONPATH=str(r / "src"), PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1")
        pins[str(entry)] = digest(patch)
        try:
            replace(entry, patch)
            if next_grant != grant:
                record(grant_path, next_grant)
                pins[str(grant_path)] = digest(grant_path.read_bytes())
            record(pins_file, pins)
            def verify(option):
                return json.loads(subprocess.check_output([str(py), "-B", str(entry), option],
                                                          cwd=r, env=env, text=True, timeout=60))
            queue = verify("--check-resume")
            if next_grant != grant:
                effective = verify("--check-grant")
                assert effective["tokens"] == next_grant["tokens"] and effective["calls"] == grant["calls"]
                assert effective["task_concurrency"] == 8 and effective["shared_opening"] == grant["shared_opening"]
                opening = grant["shared_opening"]
                assert effective["shared_max_total_tokens"] == opening["spent"] + opening["reserved"] + next_grant["tokens"]
                record(t / "EFFECTIVE-GRANT.json", effective)
        except BaseException:
            replace(entry, old)
            if next_grant != grant:
                replace(grant_path, old_grant)
            replace(pins_file, old_pins)
            raise
        if not queue:
            stage("completed", remaining=0, token_limit=next_grant["tokens"])
            return

        fcntl.flock(dispatch, fcntl.LOCK_UN)
        with (t / "coordinator.log").open("x") as log:
            proc = subprocess.Popen([str(py), "-Bu", str(entry)], cwd=r, env=env, stdin=subprocess.DEVNULL,
                                    stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        start = Path(f"/proc/{proc.pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
        receipt = dict(pid=proc.pid, start=start, at=time.time(), task_concurrency=8,
                       remaining=len(queue), runner_sha256=pins[str(entry)],
                       token_limit=next_grant["tokens"])
        record(launch_file, receipt)
        stage("activated", **{k:v for k,v in receipt.items() if k != "at"})

try:
    activate()
except Exception as exc:
    stage("blocked", detail=str(exc))
    raise
'''

START = r'''
import base64, json, os, subprocess, sys
from pathlib import Path
r = Path("/data/share/lizh639/sage-v8-semantic-frozen66-20261206")
data = json.load(sys.stdin)
change = data.pop("change")
t = r / change["directory"]
t.mkdir(exist_ok=False)
with (t / "change.json").open("x") as stream:
    json.dump(change, stream)
for name, blob in data.items():
    with (t / name).open("xb") as stream:
        stream.write(base64.b64decode(blob))
with (t / "handover.log").open("x") as log:
    process = subprocess.Popen([sys.executable, "-Bu", str(t / "handover.py")], cwd=r,
                               stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                               start_new_session=True)
print(json.dumps(dict(pid=process.pid, transition=str(t), requested_concurrency=8)))
'''

if __name__ == "__main__":
    change = dict(directory="parallel8-transition", previous_launch="RESUMED.json", launch_file="PARALLEL8.json",
                  from_tokens=20_000_000, target_tokens=20_000_000)
    if sys.argv[1:] == ["--tokens", "40000000"]:
        change.update(directory="budget40-transition", previous_launch="PARALLEL8.json", launch_file="BUDGET40.json",
                      target_tokens=40_000_000)
    elif sys.argv[1:]:
        raise SystemExit("usage: scale_wz7.py [--tokens 40000000]")
    source = {"next-entry.py": Path(__file__).with_name("wz7_frozen.py").read_bytes(),
              "handover.py": HANDOVER.encode()}
    payload = {name: base64.b64encode(data).decode() for name, data in source.items()}
    print(run(START, json.dumps(dict(payload, change=change)), timeout=50))
