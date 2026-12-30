"""Exercise frozen method loaders with synthetic prompts, no provider requests."""
import sys, os, time, socket, shutil, tempfile, types
from concurrent.futures import ThreadPoolExecutor
from suite import ROOT,BASE,SECOND,SUITES,SOURCES,catalog,sha,save,read,check

def offline(event,args):
    if event=="socket.connect" and args[0].family in (socket.AF_INET,socket.AF_INET6):
        raise RuntimeError("external sockets disabled in preflight")
    if event=="socket.getaddrinfo":
        raise RuntimeError("DNS disabled in preflight")
def check_transport(arm):
    # Legacy Responses hosts require a fresh TLS route receipt even in offline mode.
    # The original verifier performs two location lookups, followed by a keyless HEAD.
    # Afterward block all network access to model hosts, even during mock execution.
    if arm not in ("delta_v4","ead"):
        sys.path.insert(0,str(SECOND))
        import environment as e
        check(e.gate.PEER=="offline-peer-10.invalid","unexpected endpoint")
        q=e.gate.verify()
        check(not q["fallback"] and q["peer"]==e.gate.PEER and len(q["origins"])==2,
              "unverified route")
    sys.addaudithook(offline)
def reject(*a,**kw):
    raise RuntimeError("paid method blocked")
def ds(arm,out):
    old=BASE/"ead-v4-dsh-deepseek-25-20261220"
    check(sha(old/"runner.py")=="65dd31770e358b453f1fabc3854bc6240d71c6b5edf3283cebd38a4fb3ba58b9","unexpected runner")
    sys.path.insert(0,str(old))
    import runner as r
    r.gateway.call=reject
    r.gateway.token=reject
    r.plan=read(old/"campaign.json")["plan"]
    r.experiment="offline-environment"
    for p,h in r.plan["files"].items():
        check(sha(p)==h,p)
    r.rows,r.evaluate,r.host,r.launch=r.bench25.prepare_bench()
    os.chdir(r.launch.ROOT)
    r.cfg=r.plan["cfg"]
    def probe(row):
        r.probe(out,row,arm,"smoke")
        d=out/(row["benchmark"]+"-"+arm)
        x=read(d/"meter.json")
        check(x["physical"]==0 and not x["failed"] and not (d/"physical.jsonl").exists(),"unexpected transport")
        return dict(task=row["id"],mock_requests=x["logical"],tool="pwd")
    return probe

def classic(out,arm):
    if arm=="recuris":
        sys.path.insert(0,str(SECOND))
        import environment as e
        e.runtime()
        # Redirect only the evidence and temporary smoke directories, never the frozen host.
        fn=e.smoke
        smoke=types.FunctionType(fn.__code__,dict(fn.__globals__,L=out))
        def probe(row):
            smoke(row,"recuris","check")
            return dict(task=row["id"],role="recuris_initialize")
        return probe
    parent=BASE/("base-sol7-20261225" if arm=="base" else "rb-clean25-20261225")
    expected={"base":"fed57162e345ce39bb991a330276c2746f2ef559d1f89e79c657174bb71729ef",
              "reasoningbank":"9e5228dc2115d494fc89cd1b305bfdd7c31722247544eb0045e700c3a6bb8e37"}
    check(sha(parent/"runner.py")==expected[arm],"unexpected runner")
    sys.path.insert(0,str(parent))
    import runner as r
    r.init()
    check(r.D==parent,"package mismatch")
    shutil.copyfile(parent/"loader.mjs",out/"loader.mjs")
    r.D=out
    def probe(row):
        r.smoke(row)
        return dict(task=row["id"],loader=sha(out/"loader.mjs"))
    return probe

def main(arm):
    os.umask(0o077)
    key="dec19b" if arm in ("delta_v4","ead") else "dec19a"
    rows=catalog(key)
    examples=[next(x for x in rows.values() if x["benchmark"]==b) for b in SUITES]
    parent=ROOT/"runtime"/arm
    parent.mkdir(parents=True,exist_ok=True)
    if (parent/"pass.json").exists():return
    out=ROOT/("tmp/probe-"+arm+"-"+str(time.time_ns()))
    out.mkdir()
    print(arm,out,flush=True)
    check(__debug__,"requires asserts")
    check_transport(arm)
    f=ds(arm,out) if key=="dec19b" else classic(out,arm)
    with ThreadPoolExecutor(max_workers=2)as pool:
        results=list(pool.map(f,examples))
    check(not list(out.rglob("physical.jsonl")),"provider connection")
    if key=="dec19a":
        check(len(list(out.rglob("pair-identity.json")))==len(examples),"missing identity")
    save(parent/"pass.json",dict(arm=arm,probes=results,mode="offline",external_requests=0,
        receipts=str(out.relative_to(ROOT)),code=sha(__file__)))
    print("PASSED",arm,len(results),flush=True)

if __name__=="__main__":
    main(sys.argv[1])
