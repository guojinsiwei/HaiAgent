"""Publish a pinned v8 bundle and start one serial frozen-test coordinator on WZ7."""
import base64
import hashlib
import json
from pathlib import Path
import sys
import zipfile

WORK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(WORK / "SAGE_v6/experiments"))
from server_command import run

REMOTE = r'''
import base64, fcntl, hashlib, io, json, os, subprocess, sys, time, zipfile
from pathlib import Path
r=Path("/data/share/lizh639/sage-v8-semantic-frozen66-20261206")
ref=r.parent/"sage-v4-v5-learning-step8-20261125"
py=r.parent/"sage-3.0.3-zhb186-20261120/.venv/bin/python"
def read(p): return json.loads(p.read_text())
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def put(p,data):
    p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():
        assert p.read_bytes()==data, str(p)
    else:
        with p.open("xb") as stream: stream.write(data)
def put_json(p,obj): put(p,json.dumps(obj,indent=2).encode())
payload=json.load(sys.stdin)
r.mkdir(exist_ok=True)
with (r/"deploy.lock").open("a") as lock:
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    assert not (r/"LAUNCHED.json").exists() and not (r/"test").exists(), "Existing run; inspect status"
    original=read(ref/"deployment-pins.json")
    cfg=read(ref/"deployment.json")
    base=Path(cfg["base"])
    pins={k:v for k,v in original.items() if Path(k).is_relative_to(base) or
          k in {str(ref/n) for n in ("regression.py","shared_gui.py","deployment.json","matched-plan.json")}}
    for path,h in pins.items(): assert digest(Path(path))==h, "Pin mismatch: "+path
    wheel=base64.b64decode(payload["wheel"])
    assert hashlib.sha256(wheel).hexdigest()==payload["sha"]
    put(r/"sage_v8-8.0.0-py3-none-any.whl",wheel)
    with zipfile.ZipFile(io.BytesIO(wheel)) as z:
        for n in z.namelist():
            if n.startswith("sage8/") and n.endswith(".py"):
                put(r/"src"/n,z.read(n))
    for n,data in payload["files"].items(): put(r/n,base64.b64decode(data))
    plan=read(ref/"matched-plan.json")
    assert plan["test"]==payload["ids"]
    manifest={v["id"]:v["task"] for v in plan["tasks"]}
    tasks=[manifest[i] for i in plan["test"]]
    assert len(tasks)==len(payload["task_hashes"])==66
    assert all(hashlib.sha256(json.dumps(t,sort_keys=True).encode()).hexdigest()==h
               for t,h in zip(tasks,payload["task_hashes"]))
    put_json(r/"tasks.json",tasks)
    if not (r/"grant.json").exists():
        with (base/"billing.lock").open("a") as bill:
            fcntl.flock(bill,fcntl.LOCK_EX)
            state=read(base/"budget-state.json")
            put_json(r/"grant.json",dict(tokens=20_000_000,calls=66*150,task_limit=66,
                         shared_opening={k:state[k] for k in ("spent","reserved","calls")}))
    put_json(r/"account.json",dict(spent=0,reserved=0,calls=0))
    for p in [r/"tasks.json",r/"grant.json",r/"wz7_frozen.py",r/"native_environment.py",*list((r/"src").rglob("*.py"))]:
        pins[str(p)]=digest(p)
    put_json(r/"deployment-pins.json",pins)
    env=dict(os.environ,PYTHONPATH=str(r/"src"),PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1")
    for cmd in ([str(py),"-Bm","unittest","discover","-s",str(r/"checks/tests"),"-q"],
                [str(py),"-B",str(r/"wz7_frozen.py"),"--check"]):
        test=subprocess.run(cmd,cwd=r,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=100)
        print(test.stdout[-2500:],flush=True)
        if test.returncode: raise RuntimeError("Preflight failed")
    (r/"logs").mkdir(exist_ok=True)
    with (r/"coordinator.log").open("x") as log:
        p=subprocess.Popen([str(py),"-Bu",str(r/"wz7_frozen.py")],cwd=r,env=env,
                        stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
    receipt=dict(root=str(r),pid=p.pid,start=Path(f"/proc/{p.pid}/stat").read_text().split()[21],
                 wheel_sha256=payload["sha"],tasks=len(tasks),token_limit=20_000_000,task_concurrency=1)
    put_json(r/"LAUNCHED.json",receipt)
    print(json.dumps(receipt))
'''

if __name__ == "__main__":
    project = WORK / "SAGE_v8"
    wheel = next((project / "dist").glob("sage_v8-8.0.0-*.whl"))
    sha = hashlib.sha256(wheel.read_bytes()).hexdigest()
    assert sha == "0cb17d75f361399291ac3057b0a10c2461bcae7e7e15f373dd97b6819d5b3ae7"
    plan = json.loads((WORK / "SAGE_v5/runs/matched93-20261125/matched-plan.json").read_bytes())
    audit = json.loads((WORK / "SAGE_v7/audit/paired-source-receipts.json").read_bytes())
    hashes = {row["task_id"]: row["v4_grade"]["task_sha256"] for row in audit}
    sources = {"wz7_frozen.py": project / "experiments/wz7_frozen.py",
               "native_environment.py": WORK / "SAGE_v5/experiments/native_environment.py"}
    sources.update({"checks/tests/"+p.name:p for p in (project/"tests").glob("test_*.py")})
    sources.update({"releases/SAGE_v4/src/sage3/"+p.name:p for p in (WORK/"releases/SAGE_v4/src/sage3").glob("*.py")})
    def encode(p): return base64.b64encode(p.read_bytes()).decode()
    print(run(REMOTE, json.dumps(dict(wheel=encode(wheel),sha=sha, ids=plan["test"],
              task_hashes=[hashes[i] for i in plan["test"]], files={n:encode(p) for n,p in sources.items()})),timeout=180))
