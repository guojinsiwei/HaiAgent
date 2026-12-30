"""Copy only public instructions into an agent-facing host directory per task."""
from pathlib import Path
import os
from registries import ROOT as D, read, save, check, sha

def main():
    os.umask(0o077)
    scope=D/"scope.json"
    check(sha(scope)=="b2b20fb9bddd3f6b2b0a20c9b72c3aeae7dc632c5e09e3111b3443adc68135ea","scope")
    roots={"sweverified":"verified","swepro":"swepro","tb21":"tb21"}
    allow={r["task"]for r in read(D/"tb21/tasks.json") if r["state"]=="checked"}
    pins={}
    for row in read(scope):
        k=row["benchmark"]
        t=row["task"]
        if k not in roots or (k=="tb21" and t not in allow):continue
        src=D/roots[k]/"tasks"/t/"instruction.md"
        check(src.is_file() and not src.is_symlink() and src.stat().st_size>0,t)
        folder=D/"public"/k/t
        folder.mkdir(exist_ok=True,parents=True)
        check(folder.resolve()==folder,t)
        f=folder/"EVO_TASK.md"
        if not f.exists():
            with f.open("xb")as stream:stream.write(src.read_bytes())
            f.chmod(0o400)
        check(list(folder.iterdir())==[f] and not f.is_symlink() and f.stat().st_nlink==1 and sha(f)==sha(src),t)
        pins[k+":"+t]=sha(f)
    check(len(pins)==500+642+len(allow),"public inputs")
    save(D/"public-hashes.json",pins)
    print("public prompts",len(pins),"grading files exposed",0)
if __name__=="__main__":main()
