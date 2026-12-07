"""Execute a model-specific WebGames shard with the existing browser and grader."""
import fcntl
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from relay import ROOT, complete

BASE = Path("/mnt/data3/surf3/osworld-migration-20261112")
WG = BASE / "webgames-53-20261114"
SOURCE = WG / "worker.py"


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise RuntimeError("WebGames runtime differs from the expected release")
    return text.replace(old, new)


def run_case(family, method, task):
    coordinate_retry = os.environ.get("GEMINI_VAB_ATTEMPT", "")
    if coordinate_retry and (family != "gemini" or coordinate_retry != "coordinates-001"):
        raise ValueError("Invalid coordinate recovery attempt")
    out = ROOT / (coordinate_retry or "runs") / family / "webgames" / method / task.replace("/*", "-all")
    out.mkdir(parents=True, exist_ok=False)
    source = SOURCE.read_bytes()
    if hashlib.sha256(source).hexdigest() != "1680d913af91fe03c7ebafbbd1b1f79aa0cead75e37c1f7d8375bcddbf772c14":
        raise RuntimeError("WebGames worker pin changed")
    script = source.decode()
    start, end = script.index("wire=sys.stdout"), script.index("def run():")
    script = script[:start] + script[end:]
    script = replace_once(script, "    else:\n        sys.path.insert(0,str(graphbase", """    elif method=='vlaa-gui':
        from vab_vlaa_method import VLAAGUIMethod
        agent=VLAAGUIMethod(complete,runtime_root=runtime)
    elif method in ('aflow','adas'):
        from web_candidate import WebCandidate
        agent=WebCandidate(method,complete)
    elif method=='zh-b':
        sys.path.insert(0,str(graphbase""")
    script = script[:script.index("while (R/'DISPATCH-HOLD')")] + """
try:
    with contextlib.redirect_stdout(sys.stderr):
        result=run()
except Exception as exc:
    traceback.print_exc(file=sys.stderr)
    result=dict(task=tid, method=method, error=str(exc)[:500], score=None)
(out/'result.json').write_text(json.dumps(result))
"""
    sys.path.insert(0,str(WG))
    sys.argv = [str(SOURCE), method, task]
    count = 0
    def model_call(role, payload):
        nonlocal count
        count += 1
        if count > 150:
            raise RuntimeError("WebGames per-task model request limit")
        if family == "gemini" and (method in ("adas","aflow") or role == "solver"):
            from gemini_coordinates import visual_call
            return visual_call(lambda name, body: complete(family,name,body,out/"requests"),
                               role,payload,out/"coordinate-map.jsonl")
        return complete(family, role, payload, out/"requests")
    (out/"started.json").write_text(json.dumps(dict(pid=os.getpid(), at=time.time(), family=family)))
    exec(compile(script,str(SOURCE),"exec"), {"__file__":str(SOURCE), "out":out, "complete":model_call})


def dispatch(family):
    import subprocess
    lock = (ROOT / ("webgames-"+family+".lock")).open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    rows = json.loads((ROOT/"surf3.json").read_text())["tasks"]
    methods = ("agent-s3","vlaa-gui","zh-b")
    def lane(method):
        cases = [row[3] for row in rows if row[:3] == [family,"webgames",method]]
        # Pilot per method, then admit the remaining cases through the same shared leases.
        def execute(task):
            if (ROOT/"STOP").exists():
                return
            out = ROOT/"runs"/family/"webgames"/method/task.replace("/*","-all")
            if out.exists():
                return
            with (ROOT/("dispatch-"+family+".log")).open("a") as log:
                subprocess.run([sys.executable,"-B",__file__,"worker",family,method,task],stdout=log,stderr=log)
        pilot_id=next((k for k in cases if not (ROOT/"runs"/family/"webgames"/method/k.replace("/*","-all")).exists()),None)
        if pilot_id is None:
            return
        execute(pilot_id)
        pilot = ROOT/"runs"/family/"webgames"/method/pilot_id.replace("/*","-all")/"result.json"
        if not pilot.exists() or json.loads(pilot.read_text()).get("score") not in (0,1):
            return
        with ThreadPoolExecutor(5) as pool:
            list(pool.map(execute, cases))
    with ThreadPoolExecutor(len(methods)) as pool:
        list(pool.map(lane,methods))


if __name__ == "__main__":
    if sys.argv[1]=="worker":
        run_case(*sys.argv[2:])
    elif sys.argv[1]=="dispatch":
        dispatch(sys.argv[2])
