"""Recover already graded controls after optional Docker logs proved owner-only."""
from suite import ROOT,FIRST,SECOND,THIRD,catalog,read,save,sha,check
from preflight import evidence

def confirm(key):
    rows=catalog(key)
    history={"dec18": FIRST/"swe","dec19a":SECOND/"pronew","dec19b":THIRD/"pronew"}[key]
    for row in rows.values():
        if row["benchmark"]!="swepro":
            continue
        task=row["id"]
        case=ROOT/"checks"/key/task.replace(":","_")
        if not (case/"pass.json").exists():
            logs=[f for f in case.glob("check-*/error.log") if "PermissionError:" in f.read_text()
                  and "/verifier/run-script-std" in f.read_text()]
            check(len(logs)==1,"unexpected archive status "+task)
            audit=logs[0].parent/"audit"
            result=read(audit/"official.json")
            b=read(audit/"benchmark-receipt.json")
            g=read(audit/"swe-grade/official.json")
            isol=read(audit/"isolation.json")
            check(result["id"]==task==b["id"] and g["id"]==row["task"],"identity")
            check(result["score"]==g["score"]==b["score"]==0 and g["report"]==b["report"],"empty control")
            check(b["tests"]>0 or b.get("missing_required_class"),"no tests and no expected import failure")
            check(g["image"]==row["image_id"]==isol["image"] and isol["verified"] and isol["model_requests"]==0,"image")
            check((audit/"model.patch").stat().st_size==0,"control patch")
            save(case/"pass.json",dict(id=task,row=row,receipt=result,audit=str(audit.relative_to(ROOT)),
                files=evidence(audit),requests=0,suite=sha(ROOT/"suite.py"),preflight=sha(ROOT/"preflight.py"),
                archive_verified_by=sha(__file__)))
        # The historical oracle is rechecked only offline, with no patch mounted into a solver.
        file,=history.glob("pro-v2-check-*/"+row["task"]+"/gold/official.json")
        g=read(file)
        check(g["score"]==1 and g["image"]==row["image_id"] and g["tests"]>0 and g["id"]==row["task"],"oracle")
        check(g["report"]==sha(file.parent/"verifier/output.json"),"oracle hash")
        check((file.parent/"verifier/reward.txt").read_text().strip()=="1","oracle reward")
        out=case/"prior-oracle.json"
        if not out.exists():
            save(out,dict(source=str(file),receipt=g,original_hash=sha(file)))
        print("VERIFIED",key,row["task"][:45],g["tests"])
if __name__=="__main__":
    for k in ("dec18","dec19a","dec19b"):
        confirm(k)
