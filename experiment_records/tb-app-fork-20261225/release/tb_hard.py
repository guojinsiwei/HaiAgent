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
 ("cancel-async-tasks",32,FIRST,"delta-five-20261217/core/runs/ef6bd090dd6b8365bade",
  "AssertionError: []",(3,4,14,15),"c37c68eb868884e0a4230543c2026f0c6ea1c0ff12942ae3d1ad27b36da620ce"),
 ("large-scale-text-editing",40,FIRST,"delta-five-20261217/extension/runs/c87b7cc29e295701a338",
  "  /app/expected.csv",(8,28,39),"4e0be41233612831fd39bf0285dde148213c8eb5ea9855446ade7f6de25056b9"),
 ("circuit-fibsqrt",15,FIRST,"delta-five-20261217/extension/runs/3946c0c6c4c6d19967e4",
  "AssertionError: 117104",(4,7,14),"76782b30f233785a6b1c4e81cb77856296455fd2a3db8b74e2190c29d8f547ab"),
)
# Public write and exact edit operations only. No historical commands are replayed.
# Numbering is relative to all historical receipts, including skipped internal events.
RESTORE = {
    'cancel-async-tasks': ('/app/run.py',(6,17,21,25,27,28),
        '2a610a934717fe894ffb805f61eb7daef8ebdcdce0272a187fc315dd38ebee47'),
    'large-scale-text-editing': ('/app/apply_macros.vim',(11,14,20,26,31,37),
        '6b8ffd9060c67d69209fa43fd4c3b6b1a3b088ce673681c83bba4d89fa8ea7b1'),
    'circuit-fibsqrt': ('/tmp/gen.py',(5,10,11,13),
        '9919a56fea2c85541451af7f44c044f1d5edce1bb2ef746f0f81d75fcb259a52'),
}
CSV = {
    'input.csv':'5b4a07a1568b7b11f4602729cea8a8db0aba7093e6a450bbbeb08c128f0628c0',
    'expected.csv':'833cb9527dad306efe9f8f870497f6f519e3978e9c27f093bc56eb2935f41f97',
}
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
                    check(e["status"] == "completed" and call["tool"] in {"bash", "read", "glob", "grep", "write", "edit"}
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
                  skipped=list(skipped), workspace=RESTORE[task][0],edit_receipts=list(RESTORE[task][1]))
    return dict(task=task, benchmark='tb21', instruction=data[5].decode("utf-8"), id=pin, cut=cut,
                image=receipt["image_id"], initial_sha=receipt["initial_sha"],
                source_sha=receipt["source_sha"], records=records, source=source)



def restore_public(pt):
    task=pt['task']
    name,edits,digest=RESTORE[task]
    ix=[i for i in range(1,pt['cut']+1) if i not in pt['source']['skipped']]
    check(len(ix)==len(pt['records']),'public prefix length')
    by_number=dict(zip(ix,pt['records']))
    actual=tuple(i for i,e in by_number.items() if e['tool'] in ('write','edit'))
    check(actual==edits,'write set changed')
    src=None
    for i in edits:
        e=by_number[i]
        args=e['input']
        check(args['file_path']==name and e['status']=='completed','write path')
        if e['tool']=='write':
            check(src is None,'unexpected overwrite')
            src=args['content']
        else:
            old=args['old_string']
            check(src is not None and old and src.count(old)==1 and args['replace_all'] is False,
                  'ambiguous patch')
            src=src.replace(old,args['new_string'],1)
    check(hashlib.sha256(src.encode()).hexdigest()==digest,'restored bytes differ')
    def probe(i,marker):
        e=by_number[i]
        check(e['tool']=='bash' and marker in e['result'],'wrong observed failure')
        return e['input']['command']
    if task=='cancel-async-tasks':
        # The last check stresses the same cleanup condition with a second cancellation.
        for i in (16,18,26,32):
            cmd=probe(i,'AssertionError: []')
            check(cmd.count('runner.cancel()')==(2 if i==32 else 1) and
                  'run_tasks(' in cmd and 'finally:' in cmd,'wrong cancellation test')
        probe(29,'async cleanup check passed')
    elif task=='large-scale-text-editing':
        probe(15,'[exit code: 1]')
        check('cmp -s' in probe(22,'[exit code: 1]') and 'cmp -l' in probe(33,'1  40 107'),
              'missing mismatch')
        check(by_number[40]['result']==''.join(f'{h}  /app/{f}\n' for f,h in CSV.items()),'CSV hash check')
    else:
        for i,n in ((6,133872),(15,117104)):
            check('/tmp/gen.py' in probe(i,f'AssertionError: {n}') and
                  'assert nxt-32 < 32000' in by_number[i]['result'],'unexpected gate failure')
        check(src.index('assert nxt-32 < 32000') < src.index("open('/app/gates.txt','w')"),
              'unexpected gates write')
    return src.encode()


def build():
    pts=[point(*item) for item in POINTS]
    for p in pts:
        resolve(p)
        restore_public(p)
        p['restore_sha']=RESTORE[p['task']][2]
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
    check(pt==dict(point(*next(e for e in POINTS if e[0]==pt['task'])),restore_sha=RESTORE[pt['task']][2]),
          'target drift')
    args=['--network','none',*m.bind(work,'/app',False)]
    task=pt['task']
    folder=work
    if task=='large-scale-text-editing':
        # Receipt 40 confirms that the historic Vim attempts left both datasets
        # at these exact bytes. Never take data from the final graded workspace.
        for f,h in CSV.items():
            check(hashlib.sha256((work/f).read_bytes()).hexdigest()==h,'CSV state mismatch')
    elif task=='circuit-fibsqrt':
        # Use a private mutable /tmp so editors may atomically replace gen.py.
        # The static, offline check prevents masking other contents of the image.
        m.docker('run','--rm','--network','none',*m.isolated(),row['image_id'],
                 'python3','-B','-c','import os,sys; sys.exit(bool(os.listdir("/tmp")))')
        folder=d/'scratch'/'private-tmp'
        folder.mkdir(mode=0o700)
        args+=m.bind(folder,'/tmp',False)
    src=folder/Path(RESTORE[task][0]).name
    with src.open('xb') as h:
        h.write(restore_public(pt))
    check(hashlib.sha256(src.read_bytes()).hexdigest()==pt['restore_sha'],'wrong restored file')
    if task=='cancel-async-tasks':
        m.docker('run','--rm','--network','none',*m.isolated(),*m.bind(work,'/app',False),
                 row['image_id'],'python','-m','py_compile','/app/run.py')
    before=m.tree(work)
    save(d/'audit/restored.json',dict(point=pt['id'],base=pt['initial_sha'],source=pt['restore_sha'],
        file=RESTORE[task][0],edit_receipts=list(RESTORE[task][1]),public_state=before))
    m.invoke(solve,job,row['image_id'],args,'/app')
    if offline:
        check(src.is_file() and not src.is_symlink() and
              hashlib.sha256(src.read_bytes()).hexdigest()==pt['restore_sha'],'smoke modified script')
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
