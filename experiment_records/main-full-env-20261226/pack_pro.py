"""Export public inputs and evaluator-only data from the frozen public Pro v2 release."""
from pathlib import Path
import tarfile, hashlib, subprocess, json, io, re, tomllib

D=Path(__file__).resolve().parent
SRC=D.parents[1]/"tmp/SWE-bench_Pro-os"
REV="66f92766bba642462d4bbe5479e83f91f9211862"
def git(*args):
    return subprocess.check_output(["git","-C",str(SRC),*args])

def main():
    sums=git("show",REV+":v2/SHA256SUMS")
    hashes={p.removeprefix("./"):h for h,p in (line.split(None,1)for line in sums.decode().splitlines())}
    tasks=git("ls-tree","--name-only",REV+":v2/tasks").decode().splitlines()
    assert len(set(tasks))==len(tasks)==642
    assert all(re.fullmatch(r"instance_[\w.-]+",task)for task in tasks)
    entries={task:{} for task in tasks}
    source=git("-c","core.autocrlf=false","archive",REV+":v2","tasks")
    with tarfile.open(fileobj=io.BytesIO(source),mode="r:")as archive,tarfile.open(D/"pro-eval.tar.gz","w:gz")as export:
        for info in archive:
            if info.isdir(): continue
            if not info.isfile(): raise ValueError(info.name)
            pre,task,rel=info.name.split("/",2)
            if pre!="tasks" or task not in entries or ".." in rel: raise ValueError(info.name)
            if rel.startswith("solution/"):continue
            if rel not in {"instruction.md","task.toml","environment/Dockerfile","tests/config.json","tests/parser.py","tests/run_script.sh","tests/test.sh","tests/test_patch.patch"}:raise ValueError(rel)
            data=archive.extractfile(info).read()
            if hashlib.sha256(data).hexdigest()!=hashes[info.name]: raise ValueError(info.name)
            entries[task][rel]=hashes[info.name]
            if rel=="task.toml":
                tag=tomllib.loads(data.decode())["environment"].get("docker_image")
                if tag and tag!="ghcr.io/scaleapi/swe-bench_pro-v2:"+task: raise ValueError(tag)
            export.addfile(info,io.BytesIO(data))
    assert all(len(r)==8 for r in entries.values())
    out=dict(revision=REV,sha256sums=hashlib.sha256(sums).hexdigest(),files=entries,
             archive=hashlib.sha256((D/"pro-eval.tar.gz").read_bytes()).hexdigest())
    (D/"pro.json").write_text(json.dumps(out,sort_keys=True))
    print("verified",len(entries),"tasks",sum(map(len,entries.values())),"files",out["archive"])
if __name__=="__main__":main()
