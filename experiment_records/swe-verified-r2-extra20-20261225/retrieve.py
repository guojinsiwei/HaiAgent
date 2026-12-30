"""Build local retrieval from the original six public memory sources; verify again on example-host."""
from pathlib import Path
import hashlib, importlib.util, json, os, sys, uuid

B=Path(__file__).resolve().parent
OLD=B.parent/'motivation-classics-20261220'
ENGINE='f90d9cdcdb31e508d145babb99338345fdace91b9576fc6ac9180cd3f2694fbc'
TASKS='3fe2afb1964d472bfc1ce88be1faa991a8cce5b68d3ce759f28d874bed8e6e28'
ORIGINAL_PAIRS='f79c285a49787ba228a45e9cc2c08e668d1a9372d53055c862ef3a43608c662a'

def load(p):return json.loads(p.read_bytes())
def sha(data):return hashlib.sha256(data).hexdigest()
def require(ok,why):
    if not ok:raise ValueError(why)

def choose(order,items):
    if isinstance(items,list):
        by={q['task']:q for q in items}
        require(len(by)==len(items),'duplicate task name')
    else:by=items
    def one(n):
        hits=[t for t in by if t==n or t.endswith('-'+str(n))]
        require(len(hits)==1,'ambiguous ID '+str(n))
        t=hits[0]
        return {'task':t,'role':'target','goal':by[t] if isinstance(by[t],str) else by[t]['goal']}
    chosen=[one(n) for n in order]
    require(len(set(q['task'] for q in chosen))==len(order) and all(q['goal'].strip() for q in chosen),'invalid target')
    return chosen

def engine(script):
    require(not sys.flags.optimize,'do not use -O')
    require(sha(script.read_text(encoding='utf-8').encode())==ENGINE,'original retrieval script changed')
    spec=importlib.util.spec_from_file_location('frozen_retrieval',script)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def verify(root,original,pairs,targets):
    require(sha(original.read_bytes())==TASKS and sha(pairs.read_bytes())==ORIGINAL_PAIRS,'old retrieval changed')
    sources=[x for x in load(original) if x['role']=='source']
    require(len(sources)==6 and {x['task'] for x in sources}.isdisjoint(x['task'] for x in targets),'same task memory')
    data=sources+targets
    require(load(root/'tasks.json')==data,'retrieval target mismatch')
    mod=engine(root/'retrieval.py')
    mod.TASKS=root/'tasks.json'
    mod.verify(data)
    meta=load(root/'metadata.json')
    require(meta['experiment']==B.name and meta['model']['weight_sha256']==mod.FILES['model.onnx']
            and meta['model']['loaded_model']==mod.MODEL and meta['model']['backend_fingerprint'],'encoding identity')
    mapping=load(root/'pairs.json')
    prior=load(pairs)
    require(all(t not in prior or s==prior[t] for t,s in mapping.items()),'old retrieval no longer reproduced')
    return mapping

def local_targets():
    return choose(load(B/'selected.json')['order'],load(B/'tasks.json'))

def build():
    src=OLD/'retrieval'
    mod=engine(src/'retrieval.py')
    original=OLD/'data/tasks.json'
    pairs=src/'pairs.json'
    old=mod.load_tasks()
    mod.verify(old)
    data=[x for x in old if x['role']=='source']+local_targets()
    require(len(set(x['task'] for x in data))==len(data),'target appears in memory sources')
    dest=B/'retrieval'
    require(not dest.exists(),'new retrieval already exists; use verify')
    tmp=B/('.retrieval-'+uuid.uuid4().hex)
    tmp.mkdir(mode=0o700)
    (tmp/'retrieval.py').write_bytes((src/'retrieval.py').read_bytes())
    mod.ROOT=tmp
    mod.TASKS=tmp/'tasks.json'
    mod.write('tasks.json',data)
    # CACHE remains on the original, read-only model and tokenizer directory.
    mod.build(data)
    verify(tmp,original,pairs,local_targets())
    require(not dest.exists(),'retrieval collision')
    tmp.rename(dest)
    print('Retrieval ready',dest)

if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1:]==['build']:build()
    elif sys.argv[1:]==['verify']:
        verify(B/'retrieval',OLD/'data/tasks.json',OLD/'retrieval/pairs.json',local_targets())
    else:raise SystemExit('build|verify')
