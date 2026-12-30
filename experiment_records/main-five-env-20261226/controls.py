"""Two independent positive controls from historical, completed public tasks.
No solution is exposed to a workspace initialized by Suite.evaluate.
"""
import sys
import tempfile
from pathlib import Path
from suite import Suite, ROOT, BASE, check, read, save, sha
import shutil
import os

CASES={
    "dec19a": ("path-tracing", BASE/"dv4-five25-20261219/five/runs/e7b8c4d47b5f0dcc1b27/parent/scratch/work"),
    "dec19b": ("merge-diff-arc-agi-task", BASE/"ead-v4-dsh-deepseek-25-20261220/recovery-20261221/runs/873d81160215d1a4d3050ccd119b0b7e85c96cfa5b5e9b87186cdbeffce69807/scratch/work")
}

def run(key):
    os.umask(0o077)
    tempfile.tempdir=str(ROOT/"tmp")
    name,source=CASES[key]
    s=Suite(key)
    mod=s.mods["tb21"]._tb
    row=s.rows["tb21:"+name]
    check(row==mod._row("tb21",name),"task changed")
    def manifest():
        check(source.is_dir() and not source.is_symlink() and all(not p.is_symlink() and (p.is_file() or p.is_dir()) for p in source.rglob("*")),"unsafe entry")
        return {str(p.relative_to(source)):sha(p)for p in source.rglob("*")if p.is_file()}
    m=manifest()
    root=ROOT/"controls"/name
    root.mkdir(parents=True,exist_ok=True)
    if (root/"pass.json").exists():
        check(read(root/"pass.json")["input"]==m,"changed input")
        return
    dest=Path(tempfile.mkdtemp(dir=root))
    v=dest/"verifier"
    v.mkdir()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)/"work"
        shutil.copytree(source,work,symlinks=True)
        result=mod._grade(row,mod.TB/name,work,v)
    check(result["score"]==1 and result["tests"]["tests"]==result["tests"]["passed"]==5 and m==manifest(),"positive control failed")
    save(root/"pass.json",dict(task=row["id"],input=m,image=row["image_id"],result=result,
        log=str(dest.relative_to(ROOT)),ctrf=sha(v/"ctrf.json"),code=sha(ROOT/"suite.py"),model_requests=0))
    print(name,result,flush=True)
if __name__=="__main__":
    run(sys.argv[1])
