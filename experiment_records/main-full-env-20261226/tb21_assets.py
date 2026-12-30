"""Stage public task inputs and isolated grading files. Metadata-only rows never enter fetch."""
from concurrent.futures import ThreadPoolExecutor,as_completed
import fcntl, os, re, hashlib, urllib.parse, urllib.request, time, tomllib, threading, shutil, subprocess
from registries import ROOT,B,sha,read,save,check,local

SRC=B/"dv5-pair25-20261219/tbnew"
OLD=B/"delta-five-20261217/term/tb21"
TREE=SRC/"git-tree.json"
REV="12b7565679ce5006230b820666353673a133db93"
BASE="https://raw.githubusercontent.com/harbor-framework/terminal-bench-2-1/"+REV+"/"
D=ROOT/"tb21"
# Include all official names in the denominator. No task payload, pull or execution for excluded items.
INDEX_ONLY=set("feal-linear-cryptanalysis feal-differential-cryptanalysis crack-7z-hash password-recovery break-filter-js-from-html dna-insert dna-assembly protein-assembly".split())
REVIEW=set("vulnerable-secret fix-code-vulnerability".split())
def records():
    check(sha(TREE)=="bcc548ec36536ad5948abc7a41090b48a16864f46df9c6da4996c5f5505582a9",TREE)
    tree=read(TREE)
    check(tree["sha"]==REV and not tree["truncated"],"git pin")
    dep=OLD/"dataset.toml"
    check(sha(dep)=="d90b4389992d07ed6f4ab8de963a70241eaa4b60072eeaec4c3b261b6c4a6dd8","dataset")
    db={r["name"].split("/")[-1]:r["digest"] for r in tomllib.loads(dep.read_text())["tasks"]}
    out={t:{} for t in db}
    check(len(db)==89 and INDEX_ONLY|REVIEW<=set(db),"coverage")
    for k in tree["tree"]:
        parts=k["path"].split("/",2)
        if len(parts)!=3 or parts[0]!="tasks" or k["type"]!="blob":continue
        t,rel=parts[1:]
        if t not in out:continue
        if rel in ("task.toml","instruction.md") or rel.startswith("tests/"):
            check(".." not in rel.split("/") and rel and not rel.startswith("/") and k["mode"]in ("100644","100755"),rel)
            out[t][rel]=k
    check(all("task.toml" in r and "instruction.md" in r and "tests/test.sh" in r for r in out.values()),"official files")
    return db,out

class Direct(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):raise ValueError("redirect")
def fetch(pair):
    t,rel,k=pair
    check(t not in INDEX_ONLY|REVIEW,"scope")
    path=D/"tasks"/t/rel
    def correct(b):
        return len(b)==k["size"] and hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()==k["sha"]
    for p in (path,OLD/t/rel,SRC/"tasks"/t/rel,B/"dr-five25-20261219/tbnew/tasks"/t/rel):
        if p.is_file() and not p.is_symlink() and correct(b:=p.read_bytes()):break
    else:
        url=BASE+urllib.parse.quote(k["path"])
        for i in range(3):
            try:
                with urllib.request.build_opener(urllib.request.ProxyHandler({}),Direct).open(url,timeout=24)as res:
                    b=res.read(k["size"]+1)
                check(correct(b),"git object")
                break
            except Exception:
                if i==2: raise
                time.sleep(i+1)
    if not path.exists():
        path.parent.mkdir(parents=True,exist_ok=True)
        tmp=path.with_name(path.name+".part-"+str(time.time_ns()))
        tmp.write_bytes(b)
        tmp.chmod(0o500 if k["mode"]=="100755"else 0o400)
        os.replace(tmp,path)
    check(correct(path.read_bytes()),path)
    return t,rel
def images(records,local_tags):
    rows=[]
    for row in records:
        row=dict(row)
        if row["state"]=="checked":
            tag=row["tag"]
            names={tag}
            if tag=="alexgshaw/"+row["task"]+":20251031":
                names.update(s for s in local_tags if re.fullmatch(r"tb2-[a-z0-9-]+\.local/task/"+re.escape(row["task"])+":20251031",s))
            matched={k:local_tags[k] for k in names if k in local_tags}
            ids=set(matched.values())
            row.pop("image_id",None)
            if tag in matched:
                row["image_id"]=matched[tag]
                row["image_source"]="direct"
                row["alias_disagrees"]=len(ids)>1
            elif len(ids)==1:
                row["image_id"]=next(iter(ids))
                row["image_source"]="alias_needs_digest"
            elif ids:row["image_source"]="alias_conflict"
            else:row["image_source"]="missing"
        rows.append(row)
    return rows
def main():
    os.umask(0o077)
    D.mkdir(exist_ok=True)
    lk=(D/"lock").open("a")
    fcntl.flock(lk,fcntl.LOCK_EX|fcntl.LOCK_NB)
    db,files=records()
    failed={}
    jobs=[(t,k,r) for t,s in files.items() if t not in INDEX_ONLY|REVIEW for k,r in s.items()]
    with ThreadPoolExecutor(8)as pool:
        futures={pool.submit(fetch,p):p[:2]for p in jobs}
        for count,f in enumerate(as_completed(futures),1):
            try:f.result()
            except Exception as e:
                t,r=futures[f]
                failed.setdefault(t,{})[r]=type(e).__name__
            if count%20==0:save(D/"status.json",dict(phase="fetch",files_seen=count,total_files=len(jobs),failed=failed))
    out=[]
    for t in sorted(files):
        line=dict(task=t,digest=db[t],state="metadata_only")
        if t in REVIEW:line["state"]="review"
        elif t in failed:line["state"]="pending"
        elif t not in INDEX_ONLY:
            spec=tomllib.loads((D/"tasks"/t/"task.toml").read_text())
            line.update(tag=spec["environment"].get("docker_image",""),state="checked",files=len(files[t]))
        out.append(line)
    out=images(out,local())
    save(D/"tasks.json",out)
    save(D/"status.json",dict(phase="finished",ready=sum(x["state"]=="checked"for x in out),
        total=len(out),files=len(jobs),failed=failed,revision=REV))
if __name__=="__main__":main()
