"""Verify historical prefixes before constructing fresh isolated TB2.1 branches."""
import importlib.util
from functools import lru_cache
import shutil
from infra_tb import save
import hashlib
import json
from pathlib import Path


BASE = Path("/EXAMPLE_WORKSPACE")
REVISION = "12b7565679ce5006230b820666353673a133db93"

FIRST = "delta-five-20261217/term/tb21"
POINTS = (
 ("cancel-async-tasks",16,FIRST,"delta-five-20261217/core/runs/ef6bd090dd6b8365bade","AssertionError: []",
  (3,4,14,15),"7caf0eda91cb9ba1c7f338154d0f497f8d587d9d523ff5d869dcec6627bb7407"),
 ("log-summary-date-ranges",16,FIRST,"delta-five-20261217/extension/runs/894d4c3e55018740bc4a",
  "illegal reference to variable s",(3,7,15),"205e9a3ec606d891e7a72d6a1d82b0f121b8fdc1364b87c4f606fc60a9adae6e"),
)
def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def prefix(path, cut):
    raw = bytearray()
    pending, seen, records, skipped = {}, set(), [], []
    index = 0
    with path.open("rb") as stream:
        for line in stream:
            raw.extend(line)
            if not line.strip():
                continue
            e = json.loads(line)
            if e["type"] == "tool_call":
                key = e["callId"]
                check(key and key not in seen, "duplicate tool call")
                seen.add(key)
                pending[key] = e
            elif e["type"] == "tool_result":
                index += 1
                call = pending.pop(e["callId"])
                if call["tool"].startswith("kz_"):
                    skipped.append(index)
                elif e["status"] == "error":
                    # Reject old policy gates and an unexecuted image read.
                    check('"executed":false' in e["result"] or
                          (call["tool"] == "read_image" and "does not declare image input" in e["result"]),
                          "unexpected tool error")
                    skipped.append(index)
                else:
                    check(e["status"] == "completed" and call["tool"] in {"bash", "read", "glob", "grep", "write"}
                          and '"executed":false' not in e["result"], "unexpected tool")
                    records.append(dict(tool=call["tool"], input=call["input"],
                                        status=e["status"], result=e["result"]))
                if index == cut:
                    break
    check(index == cut and not pending, "incomplete cut")
    return bytes(raw), records, tuple(skipped)


def point(task, cut, cohort, run, marker, skip, pin):
    root = BASE / run
    audit = root / "parent/audit"
    paths = [root / "outcome.json", audit / "official.json", audit / "benchmark-receipt.json",
             audit / "verifier/ctrf.json", audit / "verifier/reward.txt",
             BASE / cohort / task / "instruction.md"]
    dsh = audit / "dsh.jsonl"
    raw, records, skipped = prefix(dsh, cut)
    data = [p.read_bytes() for p in paths]
    hashes = [hashlib.sha256(blob).digest() for blob in data + [raw]]
    check(hashlib.sha256(b"".join(hashes)).hexdigest() == pin, task + " source changed")
    out, official, receipt, ctrf = map(json.loads, data[:4])
    check(out["status"] == "scored" and out["job"] == root.name and
          out["task"] == official["id"] == receipt["id"] == "tb21:" + task and
          out["score"] == official["score"] == receipt["score"] == 0 and
          receipt["revision"] == REVISION and data[4].strip() == b"0" and
          receipt["tests"] == ctrf["results"]["summary"] and receipt["tests"]["failed"] > 0,
          task + " expected a verified failure")
    check(skipped == skip and marker in records[-1]["result"], task + " boundary changed")
    models = [v for v in out["versions"] if v["role"] == "solver"]
    check(len(models) == 1 and models[0]["requested"] == models[0]["returned"] == "gpt-6.1-terra",
          task + " source model changed")
    source = dict(run=str(root), experiment=out["experiment"], label=out["label"],
                  solver=models[0], versions=out["versions"], score=0, revision=REVISION,
                  files={str(p): digest.hex() for p, digest in zip(paths, hashes)},
                  dsh=str(dsh), prefix_bytes=len(raw), prefix_sha256=hashes[-1].hex(),
                  skipped=list(skipped), workspace="restore prior written source; regenerate bytecode" if task=="cancel-async-tasks" else "before CSV write")
    return dict(task=task, benchmark='tb21', instruction=data[5].decode("utf-8"), id=pin, cut=cut,
                image=receipt["image_id"], initial_sha=receipt["initial_sha"],
                source_sha=receipt["source_sha"], records=records, source=source)



def build():
    pts=[point(*item) for item in POINTS]
    for p in pts:
        row=resolve(p)
        writes=[e['input'] for e in p['records'] if e['tool']=='write']
        if p['task']=='cancel-async-tasks':
            check(len(writes)==1 and writes[0]['file_path']=='/app/run.py','async source')
            p['restore_sha']=hashlib.sha256(writes[0]['content'].encode()).hexdigest()
        else:check(not writes,'unexpected write')
    return pts

@lru_cache
def adapter():
    path=BASE/'delta-five-20261217/term/adapter_term.py'
    check(hashlib.sha256(path.read_bytes()).hexdigest()=='089e2fc91239f959ecb1ee73ff49156d5730f1f0cb16e74ee21d731437938d53','adapter drift')
    spec=importlib.util.spec_from_file_location('mixed_tb_adapter',path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def resolve(pt):
    m=adapter()
    row=m._row('tb21',pt['task'])
    check(row['revision']==REVISION and row['image_id']==pt['image'] and row['source_sha']==pt['source_sha'],'TB drift')
    return row

def run(pt,job,d,solve,offline):
    m=adapter()
    row=resolve(pt)
    work=d/'scratch/work'
    work.mkdir(parents=True)
    taskdir=m._prepare(row,work)
    check(m.tree(work)==pt['initial_sha'] and (work/'EVO_TASK.md').read_text()==pt['instruction'],'initial state mismatch')
    if pt['task']=='cancel-async-tasks':
        w,=[e for e in pt['records'] if e['tool']=='write']
        with (work/'run.py').open('xb') as h:h.write(w['input']['content'].encode())
        check(hashlib.sha256((work/'run.py').read_bytes()).hexdigest()==pt['restore_sha'],'wrong run.py')
        # Rebuild only the Python cache produced in the public prefix inside a fresh offline container.
        m.docker('run','--rm','--network','none',*m.isolated(),*m.bind(work,'/app',False),
                 row['image_id'],'python','-m','py_compile','/app/run.py')
    else:check(not (work/'summary.csv').exists(),'unintended CSV')
    before=m.tree(work)
    save(d/'audit/restored.json',dict(point=pt['id'],base=pt['initial_sha'],source=pt.get('restore_sha'),
        public_state=m.tree(work) if not pt.get('restore_sha') else pt['restore_sha']))
    m.invoke(solve,job,row['image_id'],['--network','none',*m.bind(work,'/app',False)],'/app')
    check(not any(f.is_symlink() or not (f.is_file() or f.is_dir()) for f in work.rglob('*')),'workspace links')
    if offline:check(m.tree(work)==before,'smoke modified work')
    checkout=d/'scratch/grade'
    logs=d/'audit/verifier'
    logs.mkdir()
    shutil.copytree(work,checkout)
    check(not (checkout/'test_output').exists(),'pre-existing output')
    result=m._grade(row,taskdir,checkout,logs)
    save(d/'audit/official.json',dict(result,id=row['id'],revision=row['revision'],initial_sha=pt['initial_sha'],
        image_id=row['image_id'],source_sha=row['source_sha']))
    return result['score']
