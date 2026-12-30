"""Official SWE test splits. Validate metadata before returning a pull target."""
from pathlib import Path
import json, hashlib, re, tarfile, os, subprocess, time
ROOT=Path(__file__).resolve().parent
B=ROOT.parent
REG=B/"swev-fourway-25-1207-data/registry-swebench-verified.json"
def sha(p):
    with p.open("rb")as f:return hashlib.file_digest(f,"sha256").hexdigest()
def check(t,k):
    if not t: raise ValueError(str(k))
def read(p):return json.loads(p.read_bytes())
def save(p,info):
    temp=p.with_name("."+p.name+"."+str(os.getpid())+"."+str(time.time_ns()))
    with temp.open("x")as f:json.dump(info,f,indent=2,sort_keys=True)
    os.replace(temp,p)
def tags():
    check(sha(REG)=="415513203c29c38b4bba176c56821cbdb4d4266a2fc01d5a60befb853b1ced1f",REG)
    check(sha(ROOT/"pro.json")=="87d55785ebc69035aba60c11e5c01e63f82c15dbcb59f6d8bacec26d4b0af8a6","pro")
    out={"sweverified":{},"swepro":{}}
    for obj in read(REG)["tasks"]:
        task=obj["name"]
        check(re.fullmatch("[A-Za-z0-9_.-]+",task)and obj["git_commit_id"]=="86723674f04e4209ac479d0fb75d9d9f44b4377e",task)
        out["sweverified"][task]="swebench/sweb.eval.x86_64."+task.lower().replace("__","_1776_")+":latest"
    for task in read(ROOT/"pro.json")["files"]:
        check(re.fullmatch("instance_[A-Za-z0-9_.-]+",task) and len(task)<=128,task)
        out["swepro"][task]="ghcr.io/scaleapi/swe-bench_pro-v2:"+task
    check([len(set(m.values())) for m in out.values()]==[500,642],"unique IDs")
    return out
def local():
    resp=subprocess.check_output(["docker","image","ls","--no-trunc","--format","{{.Repository}}:{{.Tag}} {{.ID}}"],text=True,timeout=60)
    return {tag:ident for tag,ident in map(str.split,resp.splitlines()) if ident.startswith("sha256:")and tag!="<none>:<none>"}
def pro():
    os.umask(0o077)
    meta=read(ROOT/"pro.json")
    tgz=ROOT/"pro-eval.tar.gz"
    check(sha(tgz)==meta["archive"],"archive")
    path=ROOT/"swepro"
    path.mkdir(exist_ok=True)
    checked=set()
    with tarfile.open(tgz,"r:gz")as ar:
        for i in ar:
            a,t,sub=i.name.split("/",2)
            check(i.isfile()and a=="tasks" and i.name not in checked and "solution" not in sub,i.name)
            h=meta["files"][t][sub]
            target=path/i.name
            check(target.resolve().is_relative_to(path.resolve()),target)
            if not target.exists():
                data=ar.extractfile(i).read()
                check(hashlib.sha256(data).hexdigest()==h,i.name)
                target.parent.mkdir(parents=True,exist_ok=True)
                with target.open("xb")as f:f.write(data)
                target.chmod(0o500 if sub.endswith(".sh") else 0o400)
            check(sha(target)==h,i.name)
            checked.add(i.name)
    check(len(checked)==642*8,len(checked))
    save(path/"status.json",dict(revision=meta["revision"],ready_ids=sorted(meta["files"]),files=len(checked),ready=642))
if __name__=="__main__":
    alltags=tags()
    pro()
    images=local()
    for suite,table in alltags.items():print(suite,len(table),sum(v in images for v in table.values()))
