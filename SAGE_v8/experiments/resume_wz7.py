"""Reconcile the WZ7 reboot and resume the existing v8 campaign."""
import base64
import json
from pathlib import Path
import sys

WORK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(WORK / "SAGE_v6/experiments"))
from server_command import run

REMOTE = r'''
import base64, fcntl, hashlib, json, os, subprocess, sys, time
from pathlib import Path

r = Path("/data/share/lizh639/sage-v8-semantic-frozen66-20261206")
base = r.parent / "sage-frozen-extension30-20261125"
python = r.parent / "sage-3.0.3-zhb186-20261120/.venv/bin/python"
entry = r / "wz7_frozen.py"
pins_path = r / "deployment-pins.json"
source = base64.b64decode(json.load(sys.stdin)["entry"])

def read(path):
    return json.loads(path.read_bytes())

def hash_bytes(value):
    return hashlib.sha256(value).hexdigest()

def write(path, data):
    tmp = path.with_name(path.name + "." + str(os.getpid()) + ".tmp")
    with tmp.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    tmp.replace(path)

def write_json(path, value):
    write(path, json.dumps(value, indent=2).encode())

def process_status(pid):
    proc = Path("/proc") / str(pid)
    try:
        fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
        return fields[19], (proc / "cmdline").read_bytes().split(b"\0")
    except (FileNotFoundError, ProcessLookupError):
        return None, []

def journal(path, category_prefix):
    with path.open() as stream:
        for line in stream:
            if category_prefix not in line:
                continue
            event = json.loads(line)
            if event.get("category", "").startswith(category_prefix):
                yield event

with (r / "deploy.lock").open("a") as deploy_lock, (r / "dispatch.lock").open("a") as dispatch:
    fcntl.flock(deploy_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    fcntl.flock(dispatch, fcntl.LOCK_EX | fcntl.LOCK_NB)
    assert not (r / "RESUMED.json").exists(), "Resume already recorded"
    assert not any((p / name).exists() for p in (r, base) for name in ("USER-STOP", "HOLD.json", "API-BLOCKED.json"))
    status = read(r / "status.json")
    launch = read(r / "LAUNCHED.json")
    for record in (status, launch):
        start, argv = process_status(record["pid"])
        assert not (start == record["start"] and str(entry).encode() in argv)
    assert status["state"] == "running" and status["index"] == 12
    task = status["task"]
    assert task == "58565672-7bfe-48ab-b828-db349231de6b"
    parent = r / "test" / task
    old = parent / "attempt-001"
    assert list(parent.glob("attempt-*")) == [old]
    boot = int(next(line.split()[1] for line in Path("/proc/stat").read_text().splitlines()
                    if line.startswith("btime ")))
    intent = read(old / "container-intent.json")
    env = read(old / "environment-status.json")
    grade = read(old / "grade.json")
    assert status["at"] <= env["at"] <= intent["at"] < boot
    assert intent["pid"] == env["pid"] == status["pid"] and env["phase"] == "native_setup"
    assert grade["task_id"] == task and grade["status"] == "initializing" and grade["score"] is None
    assert not any((old / name).exists() for name in ("events.jsonl", "result.json", "initial.png"))
    info = json.loads(subprocess.check_output(["docker", "container", "inspect", intent["name"]],
                                             text=True, timeout=10))[0]
    labels, state = info["Config"]["Labels"], info["State"]
    assert info["Name"] == "/" + intent["name"] and labels["owner"] == "lizh639"
    assert labels["experiment"] == "frozen-baselines-20261109" and labels["phase"] == "formal"
    assert state["Status"] == "exited" and state["Pid"] == 0 and not state["Restarting"]

    with (base / "billing.lock").open("a") as billing:
        fcntl.flock(billing, fcntl.LOCK_EX)
        account = read(r / "account.json")
        cap = read(r / "grant.json")
        assert cap["tokens"] == 20_000_000 and account["reserved"] == 0
        local = list(journal(r / "billing.jsonl", r.name + "."))
        shared = list(journal(base / "billing.jsonl", r.name + "."))
        assert local and local == shared
        assert all(rec["at"] < status["at"] and rec["status"] in ("reserved", "settled") for rec in local)
        reservations = [rec["id"] for rec in local if rec["status"] == "reserved"]
        settlements = [rec for rec in local if rec["status"] == "settled"]
        assert len(set(reservations)) == len(reservations) == len(settlements) == account["calls"]
        assert sorted(reservations) == sorted(e["id"] for e in settlements)
        assert sum(e["tokens"] for e in settlements) == account["spent"]
        shared_state = read(base / "budget-state.json")
        bound = read(base / "plan.json")["request_reservation_tokens"]
        opening = cap["shared_opening"]
        assert shared_state["spent"] + shared_state["reserved"] + bound <= opening["spent"] + opening["reserved"] + cap["tokens"]
        assert shared_state["calls"] < opening["calls"] + cap["calls"]

    old_pins = pins_path.read_bytes()
    old_entry = entry.read_bytes()
    pins = json.loads(old_pins)
    for name, sha in pins.items():
        assert hash_bytes(Path(name).read_bytes()) == sha, "Existing pin differs: " + name
    evidence = dict(task=task, index=status["index"], boot_epoch=boot, prior_worker=status,
                    container=dict(id=info["Id"], name=intent["name"], state=state["Status"], pid=0),
                    old_model_requests=0, old_gui_actions=0, reconciled_account=account,
                    preserved_files={name: hash_bytes((old / name).read_bytes())
                                     for name in ("container-intent.json", "environment-status.json", "grade.json")})
    backup = r / "recovery-20261206"
    backup.mkdir(exist_ok=True)
    for path, content in ((backup / entry.name, old_entry), (backup / pins_path.name, old_pins),
                          (backup / "prior-status.json", (r / "status.json").read_bytes())):
        assert not path.exists() or path.read_bytes() == content
        if not path.exists():
            write(path, content)
    proof = r / "boot-recovery.json"
    write_json(proof, evidence)
    pins[str(proof)] = hash_bytes(proof.read_bytes())
    pins[str(entry)] = hash_bytes(source)
    env_vars = dict(os.environ, PYTHONPATH=str(r / "src"), PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1")
    try:
        write(entry, source)
        write_json(pins_path, pins)
        raw = subprocess.check_output([str(python), "-B", str(entry), "--check-resume"],
                                      cwd=r, env=env_vars, text=True, timeout=40)
        queue = json.loads(raw)
        assert queue == [dict(index=i, attempt="attempt-002" if i == 12 else "attempt-001") for i in range(12, 66)]
    except BaseException:
        write(entry, old_entry)
        write(pins_path, old_pins)
        raise
    # The repaired coordinator takes the same lock and passes it to its worker.
    fcntl.flock(dispatch, fcntl.LOCK_UN)
    with (r / "coordinator-resume.log").open("x") as log:
        proc = subprocess.Popen([str(python), "-Bu", str(entry)], cwd=r, env=env_vars,
                                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                start_new_session=True)
    start, _ = process_status(proc.pid)
    receipt = dict(root=str(r), pid=proc.pid, start=start, at=time.time(), remaining=len(queue),
                   first_index=queue[0]["index"], first_attempt=queue[0]["attempt"],
                   runner_sha256=pins[str(entry)], token_limit=cap["tokens"], prior_account=account)
    write_json(r / "RESUMED.json", receipt)
    print(json.dumps(receipt))
'''

if __name__ == "__main__":
    code = Path(__file__).with_name("wz7_frozen.py").read_bytes()
    print(run(REMOTE, json.dumps({"entry": base64.b64encode(code).decode()}), timeout=120))
