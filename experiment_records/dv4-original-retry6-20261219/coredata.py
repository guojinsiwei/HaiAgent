import sys, tempfile, subprocess, os, json, traceback
from prepare import P,H,B,F,L,O,V,sha,digest,read,dump,Q
from concurrent.futures import ThreadPoolExecutor
def paths():
    os.chdir(L)
    sys.path[:0]=[str(L),str(L/'ops'),str(L/'finish'),str(F),str(F/'repair'),str(H)]
paths()
from swe import adapter_swe as swe
# Same official verifier and collection; extend the old twelve-task catalog using
# five task-specific checksums, exact image IDs and independent empty controls.
swe.VERIFIED=tuple(read(Q/'sv-materials.json'))
assert len(swe.VERIFIED)==5
def _verified(task):
    meta=read(Q/'sv-materials.json')[task]
    assert task==meta['task'] and meta['batch'] in (25,35)
    mod=swe.verified_module()
    original=mod.READ
    def read_materials(p):
        if p==mod.ROOT/'hashes.json':return {task:meta['files']}
        return original(p)
    mod.READ=read_materials
    assert mod.materialize(meta)==meta
    return mod,meta
swe._verified=_verified
old=read(B/'dr-five25-20261219/five/checked.json')
excluded=set(old['excluded'])|{j['row']['id'] for j in old['jobs']}
assert len(excluded)==50
def svrows():
    return [swe.one('sweverified',task) for task in swe.VERIFIED]

# Freeze checkout identities separately from the synthetic solve checkout.
# Only read the immutable images' original Git metadata, without a mounted solver.
def checkout_pin(row):
    ref=row['image_id']
    assert swe.image_id(ref)==ref
    task=row['task']
    mod,meta=swe._verified(task)
    expected=meta['files']['instruction.md']
    assert sha(mod.public(meta)/'instruction.md')==expected
    raw=subprocess.run(['docker','run','--pull','never','--rm','--network','none',
          '--read-only','--tmpfs','/tmp:rw,nosuid,nodev,size=64m,mode=1777',*swe.isolated(),
          '--entrypoint','/bin/bash',ref,'-ec',
          'cd /testbed; export GIT_OPTIONAL_LOCKS=0; git -c safe.directory=/testbed diff --quiet HEAD -- .; git -c safe.directory=/testbed rev-parse HEAD HEAD^{tree}'],
          check=True,capture_output=True,timeout=70)
    import re
    commit,tree=raw.stdout.decode('ascii').strip().splitlines()
    assert all(re.fullmatch('[a-f0-9]{40}',v) for v in (commit,tree))
    pin=dict(image=ref,commit=commit,tree=tree,task=expected)
    hist=swe.SV/'prep'/task/'ok.json'
    if hist.is_file():assert read(hist)==pin
    return pin

def pinned_read(p):
    if p.parent.parent==swe.SV/'prep' and p.name=='ok.json' and p.parent.name in swe.VERIFIED:
        pin=read(Q/'sv-checkouts.json')[p.parent.name]
        if p.exists():assert pin==read(p)
        return pin
    return read(p)
swe.read=pinned_read
