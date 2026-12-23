import sys, tempfile, subprocess, os, json, traceback
from prepare import P,H,B,F,L,O,V,sha,digest,read,dump
from concurrent.futures import ThreadPoolExecutor
def paths():
    os.chdir(L)
    sys.path[:0]=[str(L),str(L/'ops'),str(L/'finish'),str(F),str(F/'repair'),str(H)]
paths()
from swe import adapter_swe as swe
# Same official verifier and collection; extend the old twelve-task catalog using
# five task-specific checksums, exact image IDs and independent empty controls.
swe.VERIFIED=tuple(read(H/'sv-materials.json'))
assert len(swe.VERIFIED)==5
def _verified(task):
    meta=read(H/'sv-materials.json')[task]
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
        pin=read(H/'sv-checkouts.json')[p.parent.name]
        if p.exists():assert pin==read(p)
        return pin
    return read(p)
swe.read=pinned_read
def awrows():
    import app_plan
    from delta2_evo.deployment import launch
    data=launch.META['app_data']
    image=app_plan.image_id(launch.META['app_image'])
    assert image==app_plan.IMAGE
    seen={r['row']['group'] for r in read(V/'checked.json')['jobs']}
    seen.update(x['group'] for x in read(B/'delta-evo-r11-20261217/inventory11.json')['rows'])
    candidates=app_plan.members(data,'test_normal')-app_plan.members(data,'train')
    assert len(candidates)==168
    seen.update(x['row']['group'] for x in old['jobs'])
    rows=[]
    for t in ('09b0ee6_1','0a9d82a_1','0d01c76_1','0de03ea_1','29a7b7e_1'):
        assert t in candidates
        g='appworld:'+t.rsplit('_',1)[0]
        if g in seen:continue
        seen.add(g)
        assert (data/'tasks'/t/'ground_truth/evaluation.py').is_file()
        rows.append(dict(id='appworld:'+t,benchmark='appworld',group=g,task=t,split='validation',
             sourceSplit='test_normal',image_id=image,workdir='/app',spec=sha(data/'tasks'/t/'specs.json')))
        if len(rows)==5:break
    return rows
def offline(row):
    name=row['task']
    a=L/'offline'/name
    if (a/'verified.json').exists():
        assert read(a/'verified.json')['row']==row
        return
    a.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=a) as tmp:
        d=P(tmp)
        def mock(spec):
            p=subprocess.run(['docker','run','--rm','--pull','never','--read-only','--tmpfs','/tmp:rw,nosuid,nodev,mode=1777',
                *spec['dockerArgs'],'--entrypoint','/bin/bash',spec['image'],'-ec','test -s EVO_TASK.md && test -s /opt/evo-base/index; git rev-parse HEAD'],timeout=60,capture_output=True)
            p.check_returncode()
            return True
        try:
            result=swe.evaluate(row,dict(task=row['id'],benchmark=row['benchmark'],experiment='offline'),d/'audit',d/'case',mock)
            assert result['score']==0 and (d/'audit/model.patch').stat().st_size==0
            dump(a/'verified.json',dict(row=row,result=result))
            print('CHECKED',name,flush=True)
        except Exception:
            (a/'error.txt').write_text(traceback.format_exc())
            print('ERROR',name,flush=True)
            raise
if __name__=='__main__':
    os.umask(0o077)
    assert L==H/'five' and not (L/'launched').exists()
    aw=awrows()
    data=(L/'assets/assets/data').resolve()
    print([(x['task'],read(data/'tasks'/x['task']/'specs.json')['instruction'][:80]) for x in aw])
    sv=svrows()
    with ThreadPoolExecutor(3) as pool:
        pins=dict(zip(swe.VERIFIED,pool.map(checkout_pin,sv)))
    dump(H/'sv-checkouts.json',pins)
    prior=excluded
    assert len(aw)==len(sv)==5 and not prior.intersection(x['id'] for x in sv+aw)
    dump(H/'appworld.json',aw)
    print('Verified tasks',[r['task'] for r in sv])
    with ThreadPoolExecutor(3) as pool:list(pool.map(offline,sv))
    dump(H/'sweverified.json',sv)
