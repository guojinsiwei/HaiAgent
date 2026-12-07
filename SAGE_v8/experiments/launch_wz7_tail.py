"""Start one of the two authorized v8 tail cases on WZ7."""
import argparse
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
r=Path("/data/share/lizh639/sage-v8-semantic-frozen66-20261206")
t=r/"tail-20261206"
t.mkdir(exist_ok=True)
arg=json.load(sys.stdin)
num=arg["task"]
assert num in (65,66)
recover=arg.get("recover") is True
assert not recover or num==66
suffix="-recovered" if recover else ""
entry=r/("wz7_tail_recovered.py" if recover else "wz7_tail.py")
code=base64.b64decode(arg["body"])
compile(code,str(entry),"exec")
with (r/"deploy.lock").open("a") as guard:
    fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
    old=json.loads((r/"exit.json").read_text())
    assert old["reason"]=="Task 64 requires review: setup_error (exit 0)"
    assert not any((r/n).exists() for n in ("HOLD.json","USER-STOP","API-BLOCKED.json"))
    if not recover:
        with (r/"dispatch.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if not entry.exists():
        with entry.open("xb") as f:f.write(code)
    else:assert entry.read_bytes()==code
    if num==65 or recover:
        assert (t/"network-preflight.json").is_file()
    path=t/f"launch-{num}{suffix}.json"
    assert not path.exists()
    py=r.parent/"sage-3.0.3-zhb186-20261120/.venv/bin/python"
    command=[str(py),"-Bu",str(entry),str(num)]+(["--recover"] if recover else [])
    with (t/f"{num}{suffix}.log").open("x") as log:
        p=subprocess.Popen(command,cwd=r,stdin=subprocess.DEVNULL,
                           stdout=log,stderr=subprocess.STDOUT,start_new_session=True,
                           env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1",PYTHONUNBUFFERED="1"))
    identity=dict(task=num,pid=p.pid,start=Path(f"/proc/{p.pid}/stat").read_text().rsplit(")",1)[1].split()[19],
                  at=time.time(),source_sha256=hashlib.sha256(code).hexdigest())
    with path.open("x") as stream:json.dump(identity,stream)
print(json.dumps(identity))
'''

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("task", type=int, choices=(65, 66))
    parser.add_argument("--recover", action="store_true")
    args = parser.parse_args()
    body = base64.b64encode(Path(__file__).with_name("wz7_tail.py").read_bytes()).decode()
    print(run(REMOTE, json.dumps(dict(task=args.task, recover=args.recover, body=body))))
