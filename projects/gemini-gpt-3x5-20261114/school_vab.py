"""Bridge one WZ7 browser lease to its model meter on surf3 via SSH stdin."""
import concurrent.futures
import json
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parent
WZ="/data/share/lizh639"
SURF="/mnt/data3/surf3/gemini-gpt-3x5-20261114"
key=str(Path.home()/".ssh/cubestudio_notebook")
SSH=["ssh","-T","-o","BatchMode=yes","-o","ConnectTimeout=12",
     "-o","ServerAliveInterval=15","-o","ServerAliveCountMax=3","-o","LogLevel=ERROR"]


def case(family,method,tid,bench="vab"):
    import shlex
    web=bench=="webgames"
    slug=tid.replace("/*","-all")
    logdir=ROOT/("wz7-web-runs" if web else "wz7-runs")/family/method/slug
    logdir.mkdir(parents=True,exist_ok=False)
    with (logdir/"worker.log").open("ab") as log:
        worker=subprocess.Popen([*SSH,"-i",key,"lizh639@172.16.156.27",
            f"{WZ}/vab-webarena-lite-20261112/.venv/bin/python -Bu {WZ}/gemini-gpt-3x5-20261114/{'wz_web' if web else 'vab'}.py {family} {method} {shlex.quote(tid)}"],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log)
        meter=subprocess.Popen([*SSH,"surf3-new",
            f"cd {SURF} && python3 -Bu meter.py {family} {method} {('webgames-' if web else '')+slug}"],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log)
        try:
            for request in worker.stdout:
                json.loads(request)
                meter.stdin.write(request)
                meter.stdin.flush()
                answer=meter.stdout.readline()
                if not answer:
                    raise RuntimeError("Model meter disconnected")
                worker.stdin.write(answer)
                worker.stdin.flush()
        finally:
            worker.stdin.close()
            meter.stdin.close()
            worker.wait()
            meter.wait()
    query=subprocess.run([*SSH,"-n","-i",key,"lizh639@172.16.156.27",
        f"cat {WZ}/gemini-gpt-3x5-20261114/runs/{family}/{bench}/{method}/{shlex.quote(slug)}/result.json"],
        capture_output=True,timeout=25)
    if query.returncode==0:
        result=json.loads(query.stdout)
        (logdir/"result.json").write_text(json.dumps(result))
        return result.get("error")
    return "Missing WZ7 result"


if __name__=="__main__":
    if sys.argv[1:]!=["dispatch"]:
        case(*sys.argv[1:])
    else:
        import itertools
        items=json.loads((ROOT/"wz7.json").read_text())["tasks"]
        meta=json.loads((ROOT.parent/"vab-webarena-lite-config-20261112/test-manifest.json").read_text())
        cms={str(t["task_id"]).zfill(3) for t in meta if t["sites"]==["shopping_admin"]}
        def lane(work):
            last=None
            for f,_,m,t in work:
                if (ROOT/"STOP").exists():
                    return
                if t not in cms or (ROOT/"wz7-runs"/f/m/t).exists():
                    continue
                error=case(f,m,t)
                if error and last==error:
                    return
                last=error
        groups=[list(rows) for _,rows in itertools.groupby(items,key=lambda k:(k[0],k[2]))]
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            list(pool.map(lane,groups[::2]+groups[1::2]))
