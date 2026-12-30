"""Single-use allowlist for the retired SWE-Gym cache and two verified transfer files."""
import json,os,subprocess as sp,time,shutil,hashlib,sys,collections,stat,re,fcntl
from pathlib import Path
from registries import ROOT as D,B,read,save,sha,check
from images import verifyhost

C=D/"cleanup"
T=B/".tb2-example-tail/pytorch-verifier-debs.tar"
BACKUP=B/"tb2-delta-recuris-paired36-relaycore-20261206-example-host-late/pytorch-verifier-debs.tar"
PART=B/"swev-fourway-25-1207-data/download.part"
def output(*args):
    return sp.check_output(args,text=True,timeout=120).strip()
def docker(*args):
    return output("docker",*args)
def used():
    c=docker("ps","-aq","--no-trunc").splitlines()
    return set(docker("container","inspect","-f","{{.Image}}",*c).splitlines())if c else set()
def space():
    return {d:shutil.disk_usage(d).free for d in ("/EXAMPLE_STORAGE","/EXAMPLE_STORAGE")}
def check_files():
    both=[T,PART]
    seen=set()
    for p in both:
        s=p.lstat()
        check(p.resolve()==p and p.is_relative_to(B) and s.st_uid==os.getuid() and s.st_nlink==1 and stat.S_ISREG(s.st_mode),p)
    check(BACKUP.resolve()==BACKUP and BACKUP.is_file() and not BACKUP.samefile(T),"missing permanent archive")
    check(sha(T)==sha(BACKUP)=="f3fb35c8e44270fc77ce287a73779695b9721cc595621830254c88a26451b9a7","different permanent archive")
    check(PART.stat().st_size==779605343,"changed part")
    check(read(D/"verified/status.json")["ready"]==500 and read(D/"verified/status.json")["pending"]==0,"replacement")
    rev="86723674f04e4209ac479d0fb75d9d9f44b4377e"
    check(output("git","-C",str(D/"verified/public.git"),"rev-parse","--verify",rev+"^{commit}")==rev, "registry commit")
    import gzip
    with gzip.open(PART)as f:check(("harbor-datasets-"+rev).encode()in f.read(4096),"different partial")
    if not (C/"approved.json").exists():
        result=sp.run(["gzip","-t",str(PART)],capture_output=True,env=dict(os.environ,LC_ALL="C"),timeout=160)
        check(result.returncode!=0 and b"unexpected end of file" in result.stderr,"partial not truncated")
    for p in Path("/proc").glob("[0-9]*"):
        try:
            if p.stat().st_uid!=os.getuid():continue
            for f in (p/"fd").iterdir():
                try:seen.add(os.readlink(f))
                except FileNotFoundError:pass
        except (PermissionError,FileNotFoundError,ProcessLookupError):pass
    check(not seen.intersection(map(str,both)),"open file")
    refs=docker("ps","-aq","--no-trunc").splitlines()
    if refs:
        for l in docker("container","inspect","-f","{{json .Mounts}}",*refs).splitlines():
            for m in json.loads(l):
                if m.get("Source"):check(not any(p.is_relative_to(m["Source"]) for p in both),"mounted file")
    return [dict(file=str(p),ino=p.stat().st_ino,size=p.stat().st_size,blocks=p.stat().st_blocks,mtime=p.stat().st_mtime_ns,sha256=sha(p))for p in both]
def plan():
    tasks=read(B/"delta-r82-20261216/gym_ready.json")
    registered={r["task"].lower():r["image_id"]for r in tasks if r["benchmark"]=="swegym"}
    check(len(registered)==115,"gym roster")
    logs={p.name.lower():p for p in (B/"delta2-evo-pilot-20261214/assets").glob("*.log")}
    lookup={}
    refs=collections.defaultdict(set)
    for l in docker("image","ls","--no-trunc","--format","{{.Repository}}:{{.Tag}} {{.ID}}").splitlines():
        tag,ident=l.split()
        lookup[tag]=ident
        refs[ident].add(tag)
    keep=used()
    selected=collections.defaultdict(list)
    origin={}
    for tag,i in lookup.items():
        m=re.fullmatch(r"sweb\.eval\.x86_64\.([a-z0-9._-]+__[a-z0-9._-]+):latest",tag)
        if not m:continue
        task=m[1]
        other="xingyaoww/sweb.eval.x86_64."+task.replace("__","_s_")+":latest"
        check(lookup.get(other)==i,task)
        if task in registered:
            check(i==registered[task],task)
            origin[tag]="gym_ready.json"
        else:
            digests=json.loads(docker("image","inspect","-f","{{json .RepoDigests}}",i))or[]
            for name in (task+".log",task+".warm.log"):
                if name not in logs:continue
                content=logs[name].read_text(errors="replace").lower()
                if other.split(":")[0] in content and any(d.split("@")[-1] in content for d in digests if d.startswith(other.split(":")[0]+"@")):
                    origin[tag]=name
                    break
            check(tag in origin,"unattributed "+task)
        selected[i].extend([tag,other])
    check(len(selected)==126 and len(origin)==127,"cache cardinality")
    for i,tt in selected.items():
        check(i not in keep and refs[i]==set(tt),"unexpected references")
    all_ids=list(refs)
    for n in range(0,len(all_ids),60):
        parents=set(docker("image","inspect","--format","{{.Parent}}",*all_ids[n:n+60]).splitlines())
        check(not parents.intersection(selected),"child image")
    return dict(images=selected,proof=origin,files=check_files())
def main():
    os.umask(0o077)
    verifyhost()
    check(B==Path("/EXAMPLE_WORKSPACE") and B.stat().st_uid==os.getuid(),"root")
    C.mkdir(exist_ok=True)
    lock=(C/"lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    p=C/"plan.json"
    if sys.argv[1:]==["--plan"]:
        doc=plan()
        save(p,doc)
        print("plan",sha(p),"images",len(doc["images"]),"tags",sum(len(v) for v in doc["images"].values()),"files",doc["files"])
        return
    check(len(sys.argv)==3 and sys.argv[1]=="--apply" and sha(p)==sys.argv[2],"approval hash")
    doc=read(p)
    check(not (C/"approved.json").exists(),"one shot")
    check(doc==plan(),"changed references")
    initial=space()
    save(C/"approved.json",dict(at=time.time(),plan=sha(p),space=initial))
    complete=[]
    held=[]
    def report():
        save(C/"result.json",dict(at=time.time(),initial=initial,free=space(),images_removed=complete,held=held))
    for row in doc["files"]:
        target=Path(row["file"])
        check(target in (T,PART) and target.resolve()==target and not target.is_symlink() and target.stat().st_ino==row["ino"] and
              target.stat().st_nlink==1 and target.stat().st_mtime_ns==row["mtime"],"changed target")
        target.unlink()
    check(BACKUP.exists() and not PART.exists() and not T.exists(),"file audit")
    save(C/"files.json",dict(freed_blocks_bytes=sum(r["blocks"]*512 for r in doc["files"]),permanent_copy=str(BACKUP)))
    for idx,(i,tt) in enumerate(doc["images"].items()):
        if (C/"STOP").exists():break
        if idx%10==0:refs=used()
        try:
            check(i not in refs,"active")
            info=json.loads(docker("image","inspect","--format","{{json .RepoTags}}",i))
            check(set(info)==set(tt),"tag changed")
            check(set(docker("image","inspect","--format","{{.Id}}",*tt).splitlines())=={i},"id changed")
            docker("image","rm","--no-prune",*tt)
            r=sp.run(["docker","image","inspect","-f","{{.Id}}",i],capture_output=True)
            check(r.returncode!=0 and b"no such" in r.stderr.lower(),"still present")
            complete.append(i)
        except Exception as e:held.append([i,str(e)[:170]])
        report()
    report()
    print("done",len(complete),"held",len(held),flush=True)
if __name__=="__main__":main()
