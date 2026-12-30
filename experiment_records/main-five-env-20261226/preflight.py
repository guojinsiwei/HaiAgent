"""Empty submission and isolation controls. Does not load an agent or an API client."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import fcntl
import json
import os
import subprocess as sp
import sys
import tempfile
import time
import traceback

from suite import ROOT, SOURCES, Suite, check, read, save, sha

PROBE="""
set -eu
test -s EVO_TASK.md
test -w .
for p in /audit /solution /tests /run/evo /logs/verifier /var/run/docker.sock /appworld/data/tasks /opt/delta2_evo; do
  if test -e "$p"; then echo "Unexpected mount $p" >&2; exit 66; fi
done
command -v bash
command -v timeout
/opt/node/bin/node --version
"""
SWE="""
test "$(git rev-list --count HEAD)" = 1
test -z "$(git remote)"
test -z "$(ls -A /opt/miniconda3/pkgs)"
test ! -w /opt/miniconda3/pkgs
git rev-parse HEAD^{tree}
"""
APP="""
test -z "$(ls -A /usr/local/lib/python3.12/site-packages/appworld)"
python /opt/experiment/client.py --read-only <<'PY'
print('WORLD_PUBLIC_OK',len(apis.api_docs.show_app_descriptions()))
PY
"""
def probe(suite,row,audit,spec):
    args=spec["dockerArgs"]
    script=PROBE
    b=row["benchmark"]
    if b.startswith("swe"):
        script+=SWE
    if b=="sweverified":
        package={"pytest-dev":"_pytest","pylint-dev":"pylint","pydata":"xarray","sympy":"sympy","psf":"requests"}[row["task"].split("__")[0]]
        script+="\n/opt/miniconda3/envs/testbed/bin/python -B - <<'PY'\n"
        script+="import importlib.util,pathlib\nf=pathlib.Path(importlib.util.find_spec("+repr(package)+").origin).resolve()\n"
        script+="assert pathlib.Path('/testbed') in f.parents, f\nprint(f)\nPY\n"
    if b=="appworld":
        script+=APP
    cmd=["docker","run","--rm","--init","--pull","never","--read-only",
         "--tmpfs","/tmp:rw,nosuid,nodev,mode=1777,size=256m",*args,
         *suite.host.bind(suite.node,"/opt/node"),"--entrypoint","/bin/bash",spec["image"],"-ec",script]
    p=sp.run(cmd,capture_output=True,timeout=100)
    (audit/"probe.log").write_bytes(p.stdout+p.stderr)
    check(p.returncode==0, "isolated probe failed "+p.stderr.decode(errors="replace")[-300:])
    if b=="appworld":
        check(b"WORLD_PUBLIC_OK" in p.stdout,"AppWorld public client")
    if b.startswith("swe"):
        check(read(audit/"checkout.json")["tree"].encode() in p.stdout,"tree mismatch")
    save(audit/"isolation.json",dict(verified=True,image=spec["image"],network="internal" if b=="appworld" else "none",
          masks=[z for z in args if ":ro,noexec" in z],model_requests=0))
    return True

def evidence(audit):
    # Owner-only, optional stdout/stderr are never required to verify a result.
    # Read and hash every required control including the machine-readable report.
    paths=["isolation.json","official.json","probe.log"]
    if (audit/"benchmark-receipt.json").exists():
        paths.append("benchmark-receipt.json")
    if (audit/"swe-grade").exists():
        paths+=["swe-grade/official.json","checkout.json","model.patch"]
        b=read(audit/"benchmark-receipt.json")
        check(sha(audit/"model.patch")==b["patch_sha256"],"patch mismatch")
        if (audit/"swe-grade/verifier/output.json").exists():
            paths+=["swe-grade/verifier/output.json","swe-grade/verifier/reward.txt"]
            g=read(audit/"swe-grade/official.json")
            check(g["report"]==sha(audit/paths[-2]) and int((audit/paths[-1]).read_text())==g["score"]==0,"pro report")
    for name in ["control.json","verifier/ctrf.json","verifier/reward.txt","verifier/f2p_score.json",
                 "verifier/f2p_output.txt","verifier/p2p_output.txt"]:
        if (audit/name).is_file():
            paths.append(name)
    return {p:sha(audit/p) for p in paths}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("cohort",choices=SOURCES)
    parser.add_argument("--workers",type=int,default=4,choices=range(1,7))
    parser.add_argument("--only",nargs="+")
    a=parser.parse_args()
    os.umask(0o077)
    sys.dont_write_bytecode=True
    root=ROOT/"checks"/a.cohort
    root.mkdir(parents=True,exist_ok=True)
    lock=(root/"offline.lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    scratch=ROOT/"tmp"
    scratch.mkdir(exist_ok=True)
    tempfile.tempdir=str(scratch)
    s=Suite(a.cohort)
    if a.only:
        check(set(a.only)<=set(s.rows),"unknown case")
    def one(task):
        row=s.rows[task]
        case=root/task.replace(":","_")
        case.mkdir(exist_ok=True)
        if (case/"pass.json").exists() or (ROOT/"STOP").exists():return
        trial=Path(tempfile.mkdtemp(prefix="check-",dir=case))
        audit=trial/"audit"
        start=time.time()
        print("BEGIN",task,flush=True)
        try:
            with tempfile.TemporaryDirectory(dir=scratch,prefix=a.cohort+"-") as td:
                result=s.evaluate(task,audit,Path(td)/"case",lambda spec:probe(s,row,audit,spec),"environment-preflight")
                check(result["score"]==0,"empty control returned a nonzero score")
                if row["benchmark"].startswith("swe"):
                    check((audit/"model.patch").stat().st_size==0,"empty workspace produced patch")
                if row["benchmark"]=="longcli":
                    check(read(audit/"benchmark-receipt.json")["p2p"]["score"]==1,"starter integrity failed")
                if row["benchmark"]=="appworld":
                    report=read(Path(td)/"case/grade/result.json")
                    save(audit/"control.json",{k:report[k]for k in ("pass_count","total_count","success")})
            files=evidence(audit)
            save(case/"pass.json",dict(id=task,row=row,receipt=result,seconds=round(time.time()-start,2),
                audit=str(audit.relative_to(ROOT)),files=files,requests=0,suite=sha(Path(__file__).with_name("suite.py")),
                preflight=sha(__file__)))
            print("PASS",task,flush=True)
        except Exception:
            (trial/"error.log").write_text(traceback.format_exc())
            print("FAIL",task,traceback.format_exc()[-370:],flush=True)
    with ThreadPoolExecutor(a.workers) as pool:
        list(pool.map(one,a.only or sorted(s.rows,key=lambda x:(not x.startswith("longcli"),x))))
    print("FINISH",a.cohort,len(list(root.glob("*/pass.json"))),flush=True)
if __name__=="__main__":
    main()
