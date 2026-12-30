"""Exercise task-local TACO on the same pinned DSH host as Recuris, offline only."""
import shutil,sys,tempfile,time,types,os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from suite import ROOT,SECOND,SUITES,catalog,check,save,read,sha
from runtime import check_transport

def main():
    os.umask(0o077)
    rows=catalog("dec19a")
    target=ROOT/"runtime"/"taco-local"
    target.mkdir(parents=True,exist_ok=True)
    if (target/"pass.json").exists():return
    out=ROOT/("tmp/probe-taco-"+str(time.time_ns()))
    out.mkdir()
    check_transport("taco-local")
    import environment as e
    e.runtime()
    assets=ROOT/"assets"
    evidence=read(assets/"taco-hashes.json")
    check(all(sha(assets/p)==h for p,h in evidence.items()),"package")
    manifest={p:h for p,h in read(SECOND/"recuris.json").items()if p.startswith("dsh-baselines/")}
    check(all(sha(e.L/"rfiles"/p)==h for p,h in manifest.items()),"shared baseline")
    manifest.update({p:h for p,h in evidence.items()if p.startswith("taco-dsh/")})
    src=manifest["taco-dsh/src/plugin.mjs"]
    lock=e.digest(manifest)
    loader=(SECOND/"recuris-loader.mjs").read_text()
    for before,after in [(e.R,src),("recuris_initialize","taco_planner"),("recuris","taco"),
                         ("Recuris","TACO"),("length!==15","length!=="+str(len(manifest))),
                         ("sourceCount:15","sourceCount:"+str(len(manifest)))]:
        check(before in loader,"host version changed")
        loader=loader.replace(before,after)
    (out/"taco-loader.mjs").write_text(loader)
    save(out/"source.json",manifest)
    def probe(row):
        case=e.case(row,"delta","offline-taco-"+str(time.time_ns()))
        base=e.engine.make(row,"parent",case["experiment"],case["policy"])
        job=dict(base,source=src,pluginLock=lock)
        audit=out/row["benchmark"]
        audit.mkdir()
        with tempfile.TemporaryDirectory(dir=out) as temp:
            t=Path(temp)
            work=t/"work"
            work.mkdir()
            (work/"EVO_TASK.md").write_text("Offline smoke test. Reply OK.")
            def invoke(spec):
                mounts=e.engine.prepare_files(base,t)
                plugin=t/"host/rfiles"
                shutil.copytree(e.L/"rfiles/dsh-baselines",plugin/"dsh-baselines")
                shutil.copytree(assets/"taco-dsh",plugin/"taco-dsh")
                save(plugin/"source.json",manifest)
                (t/"host/pair-loader.mjs").write_text(loader)
                def bind(a,b,read_only=True):
                    return e.host.bind(mounts.get(a,a),b,read_only)
                run=e.launch.solve
                sim=types.FunctionType(run.__code__,dict(run.__globals__,bind=bind),run.__name__,run.__defaults__)
                sim.__kwdefaults__=run.__kwdefaults__
                check(spec["dockerArgs"][spec["dockerArgs"].index("--network")+1]=="none","offline only")
                spec["dockerArgs"].extend(e.host.bind(assets/"taco-python","/opt/kz-python"))
                sim(job=job,spec=spec,directory=audit,evo_policy=t/"policy.json",offline=True)
                return True
            e.host.invoke(invoke,job,row["image_id"],["--network","none",*e.host.bind(work,row["workdir"],False)],row["workdir"])
        meta=read(audit/"pair-identity.json")
        calls=[x for x in e.engine.lines(audit/"provider-events.jsonl")if x["event"]=="request"]
        check(meta["source"]==src and meta["method"]=="taco" and calls and calls[0]["role"]=="taco_planner","TACO planner")
        check(not any(x["event"] in ("headers","settled") for x in e.engine.lines(audit/"host-ledger.jsonl")),"transport")
        return dict(task=row["id"],role="taco_planner",plugin=src)
    with ThreadPoolExecutor(2)as pool:
        results=list(pool.map(probe,[next(x for x in rows.values()if x["benchmark"]==b)for b in SUITES]))
    save(target/"pass.json",dict(arm="taco-local",probes=results,mode="offline",external_requests=0,
         receipts=str(out.relative_to(ROOT)),code=sha(__file__)))
    print("PASSED taco-local",len(results))
if __name__=="__main__":main()
