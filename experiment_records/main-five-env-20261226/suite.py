"""A pinned, agent-independent host. Load one catalog per interpreter."""
from pathlib import Path
import hashlib
import importlib
import json
import os
import sys
import types

ROOT = Path(__file__).resolve().parent
BASE = ROOT.parent
FIRST = BASE / "delta-five-20261217"
SECOND = BASE / "dr-five25-20261219"
THIRD = BASE / "dv5-pair25-20261219"
SOURCES = {
    "dec18": (BASE/"v3-five25-sol-20261218/five", FIRST,
              "5c131c5a86390f3aa1d86a508f9b2a47678d598b9957c9bba77d18e31145c798"),
    "dec19a": (SECOND/"five", SECOND,
               "77baa72a958e472578dcfd3e0b9afaa41c50585ba025b665c84627e53eb3af59"),
    "dec19b": (BASE/"dv4-original-25-20261219/live", THIRD,
               "c7c82b9b0a46d1528f5cba7712597542b8bafd070222a8dd956bf3273be81447"),
}
SUITES = ("appworld", "tb21", "sweverified", "swepro", "longcli")
GIT_TASK = "merge-diff-arc-agi-task"
TIMEOUTS = {"query-optimize": 10800}
_ACTIVE = None

def read(path):
    return json.loads(Path(path).read_bytes())

def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def check(cond, reason):
    if not cond:
        raise RuntimeError(reason)

def save(path, v):
    with Path(path).open("x") as f:
        json.dump(v, f, sort_keys=True, indent=2, ensure_ascii=False)

def catalog(key):
    host, _, pin = SOURCES[key]
    src = host / "checked.json"
    check(sha(src)==pin, "manifest changed")
    manifest=read(src)
    for path,digest in manifest["files"].items():
        check(sha(path)==digest, "changed source "+path)
    rows={}
    for j in manifest["jobs"]:
        r=j["row"]
        check(rows.setdefault(r["id"],r)==r, "mismatched pair")
    check(len(rows)==25 and all(sum(x["benchmark"]==k for x in rows.values())==5 for k in SUITES), "coverage")
    return rows

def patch_grader(key, mod):
    # Only the private TB scorer sees these changes. No changes to the source tree.
    if key=="dec18":
        return
    tb=mod._tb
    if key=="dec19a":
        path=BASE/"dv4-five25-20261219/path_verify.py"
        check(sha(path)=="d44d0ee03748376624a7c97ff698de4777e088aab5753f45eed985a989c43ae1","path verifier")
        sys.path.insert(0,str(path.parent))
        import path_verify
        path_verify.install(mod)
        return
    git=ROOT/"assets/git"
    lib=ROOT/"assets/libpcre2-8.so.0"
    check(sha(git)=="c3edb15c9715b79fcfb1fa978256cdfc14a9ad72a4a8d5680a9fc5ebc6a57e0e" and
          sha(lib)=="2ee0f443107012eefbce274fe61b18cd3a04d7e7824200eaae0c55fb65e6f1ea","git dependencies")
    original=tb._grade
    def bind(src,dst,read_only=True):
        args=tb.bind(src,dst,read_only)
        if dst!="/wheels":
            return args
        marker="LD_LIBRARY_PATH=/usr/local/lib:/usr/local/aux"
        check(marker in args, "verifier mount changed")
        args[args.index(marker)]="LD_LIBRARY_PATH=/opt/gitlib:/usr/local/lib:/usr/local/aux"
        return args+mod._bind(git,"/usr/bin/git")+mod._bind(lib,"/opt/gitlib/libpcre2-8.so.0")
    with_git=types.FunctionType(original.__code__,dict(original.__globals__,bind=bind))
    def grade(row,source,workspace,logs):
        name=row["task"]
        if name==GIT_TASK:
            result=with_git(row,source,workspace,logs)
            check("No such file or directory: 'git'" not in (logs.parent/"grading.log").read_text(errors="replace"),"git missing")
            return result
        if name in TIMEOUTS:
            check(row["grade_timeout"]==1800,"unexpected verifier time")
            row=dict(row,grade_timeout=TIMEOUTS[name])
        return original(row,source,workspace,logs)
    tb._grade=grade

def isolate(row,spec):
    """The solver and its public review tools must use the same filtered spec."""
    args=spec["dockerArgs"].copy()
    check(spec["workspace"]==row["workdir"] and spec["image"]==row["image_id"],"wrong environment")
    check(args.count("--network")==1 and "--privileged" not in args,"network or privileges")
    net=args[args.index("--network")+1]
    masks=[]
    if row["benchmark"]=="appworld":
        from delta2_evo.datasets import host
        check(net.startswith("delta2-") and host.docker("network","inspect","--format","{{.Internal}}",net).strip()==b"true","world network")
        masks.append("/usr/local/lib/python3.12/site-packages/appworld")
    else:
        check(net=="none","external network")
    if row["benchmark"].startswith("swe"):
        masks.append("/opt/miniconda3/pkgs")
    for folder in masks:
        args.extend(["--tmpfs",folder+":ro,noexec,nosuid,nodev,size=1m"])
    return dict(spec,dockerArgs=args)

class Suite:
    def __init__(self,key):
        global _ACTIVE
        check(_ACTIVE is None, "use a new process for each catalog")
        _ACTIVE=key
        self.key=key
        self.rows=catalog(key)
        root,adapters,_=SOURCES[key]
        root=root.resolve()
        os.chdir(root)
        sys.path[:0]=[str(root),str(FIRST),str(adapters)]
        from delta2_evo.datasets import host
        from delta2_evo.deployment import launch
        check(launch.ROOT==root and Path(host.__file__)==root/"delta2_evo/datasets/host.py","runtime")
        self.host=host
        self.data=launch.META["app_data"].resolve()
        self.app_image=launch.META["app_image"]
        self.node=launch.ASSETS/"node"
        import app_plan
        self.normal=app_plan.members(self.data,"test_normal")-app_plan.members(self.data,"train")
        from swe import adapter_swe as sv
        if key=="dec18":
            from term import adapter_long as long, adapter_term as tb
            from swe import adapter_pro as pro
        else:
            tb,long,pro=[importlib.import_module(n+".adapter")for n in ("tbnew","longnew","pronew")]
            check(all(Path(m.__file__).parents[1]==adapters for m in (tb,long,pro)), "mixed adapters")
        if key=="dec19b":
            helper=BASE/"ead-v4-dsh-deepseek-25-20261220/bench25.py"
            check(sha(helper)=="e344c184ecbba1482d9979c533784302bb1b175544010c417eac7d05654f5397","Verified helper")
            sys.path.insert(0,str(helper.parent))
            import bench25
            sv=bench25._verified_adapter()
        else:
            sv.VERIFIED=tuple(r["task"]for r in self.rows.values()if r["benchmark"]=="sweverified")
        self.mods=dict(tb21=tb,longcli=long,sweverified=sv,swepro=pro)
        patch_grader(key,tb)
        for img in set(r["image_id"]for r in self.rows.values()):
            check(host.image_id(img)==img,"image change")
        for r in self.rows.values():
            if r["benchmark"]=="appworld":
                check(r["task"] in self.normal and r["sourceSplit"]=="test_normal" and
                      r["image_id"]==app_plan.IMAGE==host.image_id(self.app_image) and
                      sha(self.data/"tasks"/r["task"]/"specs.json")==r["spec"],"AppWorld drift")

    def evaluate(self,task,audit,scratch,solve,experiment):
        row=self.rows[task]
        b=row["benchmark"]
        check(audit.is_absolute() and scratch.is_absolute() and not scratch.exists(),"fresh absolute paths required")
        audit.mkdir(parents=True,exist_ok=False)
        job=dict(task=task,benchmark=b,experiment=experiment,group=row["group"],split=row["split"])
        def invoke(spec):
            return solve(isolate(row,spec))
        if b=="appworld":
            scratch.mkdir()
            env,score=self.host.appworld(row["task"],job,scratch,invoke,self.data,self.app_image)
        else:
            result=self.mods[b].evaluate(row,job,audit,scratch,invoke)
            check(result["id"]==task,"wrong task returned")
            save(audit/"benchmark-receipt.json",result)
            env,score=self.host.digest(row),result["score"]
        check(score in (0,1),"no official score")
        out=dict(id=task,score=int(score),environment=env)
        f=audit/"official.json"
        if f.exists():
            check(read(f)["score"]==score and read(f)["id"]==task,"score conflict")
        else:
            save(f,out)
        return out
