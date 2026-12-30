"""Pin official SWE-bench Verified Harbor materials on example-host, with no solution scripts.

Only instruction.md may be passed to the agent. In particular, tests/config.json is
an original grading artifact containing reference information and must remain private.
"""
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess as sp
import time

ROOT = Path(__file__).resolve().parent
REGISTRY = ROOT.parents[1] / "swev-fourway-25-1207-data/registry-swebench-verified.json"
LOCK = "415513203c29c38b4bba176c56821cbdb4d4266a2fc01d5a60befb853b1ced1f"
SOURCE = "https://github.com/laude-institute/harbor-datasets.git"
REV = "86723674f04e4209ac479d0fb75d9d9f44b4377e"
SUB = "datasets/swebench-verified"
REPO = ROOT / "public.git"
FILES = {"instruction.md", "task.toml", "environment/Dockerfile", "tests/test.sh", "tests/config.json"}
ENV = dict(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null", GIT_TERMINAL_PROMPT="0",
           PATH="/usr/bin:/bin", LANG="C")

def check(cond, msg):
    if not cond:
        raise ValueError(msg)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def atomic(path, data, mode=0o600):
    tmp = path.with_name("." + path.name + ".part." + str(os.getpid()))
    with tmp.open("xb") as out:
        out.write(data)
    tmp.chmod(mode)
    tmp.replace(path)

def publish(name, obj):
    atomic(ROOT / name, (json.dumps(obj, sort_keys=True, indent=2) + "\n").encode())

def git(*args, src=None):
    return sp.run(["git", "-C", str(REPO), "-c", "protocol.version=2", "-c", "http.version=HTTP/1.1",
                   *args], input=src, capture_output=True, check=True, timeout=120, env=ENV).stdout

def catalog():
    check(sha(REGISTRY.read_bytes()) == LOCK, "registry changed")
    pool = {}
    for item in json.loads(REGISTRY.read_bytes())["tasks"]:
        t = item["name"]
        check(item["git_url"] == SOURCE and item["git_commit_id"] == REV and
              item["path"] == SUB + "/" + t and re.fullmatch("[a-z0-9-]+__[a-z0-9-]+", t), t)
        check(t not in pool, "duplicate " + t)
        pool[t] = {}
    check(len(pool) == 500, "registry size")
    if not REPO.exists():
        sp.run(["git", "init", "--quiet", "--bare", str(REPO)], env=ENV, check=True)
        git("remote", "add", "origin", SOURCE)
        for k,v in (("core.repositoryformatversion","1"), ("extensions.partialclone","origin"),
                    ("remote.origin.promisor","true"), ("remote.origin.partialclonefilter","blob:none")):
            git("config", k, v)
    check(not REPO.is_symlink() and git("remote","get-url","origin").decode().strip()==SOURCE, "git origin")
    if not (REPO / "shallow").exists():
        git("fetch","-q","--depth=1","--no-tags","--filter=blob:none","origin",REV)
    for line in git("ls-tree", "-r", REV + ":" + SUB).decode().splitlines():
        hdr, name = line.split("\t")
        t, rel = name.split("/", 1)
        if rel == "solution/solve.sh":
            continue
        mode, kind, oid = hdr.split()
        check(t in pool and rel in FILES and kind == "blob" and mode in {"100755","100644"}
              and re.fullmatch("[0-9a-f]{40}",oid), name)
        pool[t][rel] = oid
    check(all(set(v) == FILES for v in pool.values()), "missing materials")
    return pool

def verify(oid, data):
    actual=hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
    check(actual == oid and data, "git object mismatch " + oid)

def grab(objects):
    ids = sorted(objects)
    git("fetch", "-q", "--no-tags", "--no-recurse-submodules", "--filter=blob:none", "origin", *ids)
    stream = io.BytesIO(git("cat-file","--batch", src=("\n".join(ids)+"\n").encode()))
    payload={}
    for oid in ids:
        name, kind, size = stream.readline().decode("ascii").split()
        check(name == oid and kind == "blob", "wrong object name")
        body = stream.read(int(size))
        check(stream.read(1) == b"\n", "truncated object")
        verify(oid,body)
        payload[oid] = body
    return payload

def main():
    os.umask(0o077)
    check(ROOT == Path("/EXAMPLE_WORKSPACE/main-full-env-20261226/verified"), "deployment root")
    lock = (ROOT / "assets.lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    pool=catalog()
    tasks=ROOT / "tasks"
    tasks.mkdir(exist_ok=True)
    check(not tasks.is_symlink(), "unsafe path")
    ready,failures={},{}
    def update(phase):
        pending=sorted(pool.keys()-ready.keys())
        info=dict(phase=phase,revision=REV,registry_sha256=LOCK,total=len(pool),ready=len(ready),
                  pending=len(pending),ready_ids=sorted(ready),pending_ids=pending,errors=failures,
                  model_requests=0,updated_at=time.time(),public_file="instruction.md")
        publish("sha256.json",ready)
        publish("status.json",info)
        print(phase,len(ready),len(pending),len(failures),flush=True)
    def audit(t):
        path=tasks/t
        check(path.is_dir() and not path.is_symlink(), t)
        paths=[p for p in path.rglob("*")]
        check(not any(p.is_symlink()for p in paths) and {str(p.relative_to(path)) for p in paths if p.is_file()}==FILES,t)
        sums={}
        for rel,oid in pool[t].items():
            data=(path/rel).read_bytes()
            verify(oid,data)
            sums[rel]=sha(data)
        check(json.loads((path/"tests/config.json").read_bytes())["instance_id"]==t,t)
        ready[t]=sums
    for t in sorted(pool):
        if (tasks/t).exists():
            audit(t)
    publish("git-objects.json",dict(commit=REV,source=SOURCE,files=pool))
    rest=sorted(pool.keys()-ready.keys())
    update("preparing")
    for start in range(0,len(rest),50):
        if (ROOT/"STOP").exists():
            update("stopped")
            return
        batch=rest[start:start+50]
        oids={o for t in batch for o in pool[t].values()}
        for retry in range(3):
            try:
                payload=grab(oids)
                break
            except (sp.CalledProcessError,sp.TimeoutExpired) as exc:
                print("fetch failure",start,retry,type(exc).__name__,(exc.stderr or b"")[-180:],flush=True)
                if retry < 2:
                    time.sleep(4*(retry+1))
                else:
                    failures.update({t:"git transfer failed" for t in batch})
        else:
            update("preparing")
            continue
        for t in batch:
            stage=ROOT/("stage-"+str(os.getpid())+"-"+t)
            stage.mkdir()
            for rel,oid in pool[t].items():
                dst=stage/rel
                dst.parent.mkdir(exist_ok=True)
                atomic(dst,payload[oid],0o700 if rel=="tests/test.sh" else 0o600)
            stage.rename(tasks/t)
            audit(t)
        update("preparing")
    update("verified" if len(ready)==len(pool) else "incomplete")

if __name__=="__main__":
    main()
