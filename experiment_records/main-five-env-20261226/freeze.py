"""Snapshot or recheck a non-production testbed. Never run a solver or pull an image."""
from collections import Counter
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from suite import ROOT, BASE, SOURCES, SUITES, TIMEOUTS, catalog, check, read, sha

ARMS = ("base", "delta_v4", "recuris", "reasoningbank", "ead", "taco-local")
HOLD = {"longcli:ap1400_2_hw26": "Upstream HW4/5 and HW2/6 instructions conflict. Review before sampling."}
def digest(b):
    return hashlib.sha256(b).hexdigest()

def encode(x):
    return (json.dumps(x, sort_keys=True, indent=2, ensure_ascii=False)+"\n").encode()

def main():
    os.umask(0o077)
    create = sys.argv[1:]==["--create"]
    check(create or not sys.argv[1:], "usage: freeze.py [--create]")
    data = {}
    def record(f):
        check(f.is_file() and not f.is_symlink(), str(f))
        data[str(f.relative_to(ROOT))]=sha(f)
        return read(f)
    code={str(p.relative_to(ROOT)):sha(p) for p in ROOT.glob("*.py")}
    data.update(code)
    for p in (ROOT/"assets").rglob("*"):
        if p.is_file() and "__pycache__" not in p.parts and p.suffix!=".pyc":
            data[str(p.relative_to(ROOT))]=sha(p)
    v=SOURCES["dec19b"][0]
    node=v/"assets/node/bin/node"
    version=subprocess.check_output([node,"--version"],text=True).strip()
    package=v/"assets/kz/node_modules/@deepseek-ai/dsh/package.json"
    dsh=read(package)
    native={p.name:sha(p) for p in (v/"native").glob("*.mjs")}
    delta=digest(json.dumps(native,sort_keys=True,separators=(",",":")).encode())
    check(len(native)==45 and delta=="d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea","Delta v4")
    catalog_rows=[]
    rows={}
    pos=0
    csv_buf=io.StringIO(newline="")
    w=csv.writer(csv_buf,lineterminator="\n")
    w.writerow(["cohort","benchmark","task","image_id","network","empty_control","grade_timeout_override_s","history","review","receipt"])
    for key in SOURCES:
        for task,r in sorted(catalog(key).items()):
            check(task not in rows and task==r["id"],task)
            rows[task]=r
            b=r["benchmark"]
            p=ROOT/"checks"/key/task.replace(":","_")/"pass.json"
            x=record(p)
            a=ROOT/x["audit"]
            check(a.resolve().parent.parent==p.parent and x["row"]==r and x["requests"]==0,task)
            check(x["suite"]==code["suite.py"] and x["preflight"] in code.values(),task)
            check(x["receipt"]["score"]==0 and x["receipt"]["id"]==task and read(a/"official.json")["score"]==0,task)
            for name,h in x["files"].items():
                f=a/name
                check(f.resolve().is_relative_to(a) and sha(f)==h,str(f))
            iso=read(a/"isolation.json")
            check(iso["verified"] and iso["image"]==r["image_id"] and iso["model_requests"]==0,task)
            check(iso["network"]==("internal" if b=="appworld" else "none"),task)
            if b.startswith("swe"):
                g=read(a/"swe-grade/official.json")
                check((a/"model.patch").stat().st_size==0 and g["score"]==0 and g["image"]==r["image_id"],task)
                report="output.json" if b=="swepro" else "report.json"
                check(g["report"]==sha(a/"swe-grade/verifier"/report),task)
                if b=="swepro":
                    y=record(p.with_name("prior-oracle.json"))
                    h=Path(y["source"])
                    check(y["original_hash"]==sha(h) and read(h)==y["receipt"] and y["receipt"]["score"]==1,task)
                    check(y["receipt"]["image"]==r["image_id"] and y["receipt"]["report"]==sha(h.parent/"verifier/output.json"),task)
                    pos+=1
            if b=="longcli":
                check(read(a/"benchmark-receipt.json")["p2p"]["score"]==1,task)
            override=TIMEOUTS.get(r["task"]) if b=="tb21" and key=="dec19b" else None
            receipt=str(p.relative_to(ROOT))
            w.writerow([key,b,r["task"],r["image_id"],iso["network"],0,override or "","seen",HOLD.get(task,""),receipt])
            catalog_rows.append(dict(cohort=key,row=r,receipt=receipt,seen_before=True,review=HOLD.get(task),
                                     grade_timeout_override_s=override,control_sha256=sha(p)))
    check(len(rows)==75 and pos==15 and set(HOLD)<=set(rows),"inventory")
    images=sorted({r["image_id"] for r in rows.values()})
    ids=subprocess.check_output(["docker","image","inspect","--format","{{.Id}}",*images],text=True,timeout=40).splitlines()
    check(ids==images,"local images")
    for name in ("merge-diff-arc-agi-task","path-tracing"):
        ctrl=record(ROOT/"controls"/name/"pass.json")
        t=ctrl["result"]["tests"]
        check(t["passed"]==t["tests"]==5 and ctrl["result"]["score"]==1 and ctrl["model_requests"]==0,name)
        check(ctrl["image"]==rows["tb21:"+name]["image_id"] and ctrl["ctrf"]==sha(ROOT/ctrl["log"]/"verifier/ctrf.json"),name)
    methods={}
    for arm in ARMS:
        z=record(ROOT/"runtime"/arm/"pass.json")
        check(z["code"] in code.values() and z["arm"]==arm and z["mode"]=="offline" and z["external_requests"]==0,arm)
        check(sorted(rows[t["task"]]["benchmark"] for t in z["probes"])==sorted(SUITES),arm)
        path=ROOT/z["receipts"]
        check(path.is_dir() and not list(path.rglob("physical.jsonl")),arm)
        methods[arm]=[t["task"] for t in z["probes"]]
    counts=Counter(r["benchmark"] for r in rows.values())
    summary=dict(host="example-host",mode="environment-validation-only",formal_run=False,model_requests=0,
                 historical_controls=counts,unique_images=len(images),empty_grades=len(rows),
                 tb_positive_regrades=2,swepro_prior_positives_verified=pos,
                 offline_probes={k:len(v) for k,v in methods.items()},review=HOLD,
                 node=version,dsh=dsh["version"],delta_v4_sha256=delta)
    full=dict(summary=summary,rows=catalog_rows,loader_checks=methods,
              sources={k:dict(root=str(a),adapters=str(b),manifest_sha256=c) for k,(a,b,c) in SOURCES.items()},
              node_sha256=sha(node),dsh_package_sha256=sha(package),native=native,
              routing=dict(primary="example-host",wz7_image_download=False,model_access="disabled"))
    exports={"cases.csv":csv_buf.getvalue().encode(),"catalog.json":encode(full),"overview.json":encode(summary)}
    data.update({k:digest(b) for k,b in exports.items()})
    exports["SHA256SUMS"]="".join(f"{h}  {name}\n" for name,h in sorted(data.items())).encode()
    for n,b in exports.items():
        p=ROOT/n
        if create and not p.exists():
            with p.open("xb") as f:
                f.write(b)
        check(p.read_bytes()==b,"snapshot mismatch "+n)
        print(n,sha(p))
    print("VERIFIED",len(rows),"cases",len(images),"images",len(data),"file pins")
if __name__=="__main__":
    main()
