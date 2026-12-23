"""Construct one source-locked deployment using the existing read-only environment."""
import os,sys,hashlib,json,re,tarfile
from pathlib import Path as P
H=P(__file__).resolve().parent
B=H.parent
D=B/'dr-five25-20261219'
F=B/'delta-five-20261217'
O=B/'paired-five25-repair-20261218/five'
W=B/'five25-wire6-20261218'
OLD='5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6'
def read(p):return json.loads(P(p).read_bytes())
def sha(p):return hashlib.sha256(P(p).read_bytes()).hexdigest()
def digest(o):return hashlib.sha256(json.dumps(o,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def copy(dest,data):
    dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.exists():
        assert not dest.is_symlink() and dest.read_bytes()==data,dest
        return
    with dest.open('xb') as f:f.write(data)
def free():
    return not any((r/f).exists() for r in (H,L) for f in ('USER-STOP','HOLD','STOP','PAID_START_HOLD'))
assert __debug__ and H==P('/mnt/data3/surf3/dv4-five25-20261219')
assert sha(D/'five/checked.json')=='77baa72a958e472578dcfd3e0b9afaa41c50585ba025b665c84627e53eb3af59'
prior=read(D/'five/checked.json')
assert sha(O/'checked.json')=='20f25079602cdcad0655554c0af588b2d450337d665e09a6eb61ab264ac4ddcd'
assembly=read(O/'checked.json')['files']
files=read(H/'source.json')
N=digest(files)
assert sha(H/'source.json')==N and 'plugin.mjs' in files and len(files)>=44
assert all(re.fullmatch(r'[A-Za-z0-9_.-]+\.mjs',n) and re.fullmatch(r'[a-f0-9]{64}',v) for n,v in files.items())
L=H/('runtime-'+N[:20])
cfg=dict(prior['configuration'])
assert (cfg['model'],cfg['effort'],cfg['api_slots'],cfg['max_tools'],cfg['limit_cny'],cfg['max_requests'])==('gpt-6.2-sol','low',16,600,50,400)
assert cfg['exclude_queue'] and cfg['zero_prefix'] and cfg['wall']==7200 and cfg['pro_wall']==3000
assert cfg.pop('delta')==OLD
cfg.pop('recuris');cfg.pop('recuris_lock')
cfg.update(name=H.name,workers=8,per_arm=8,delta_v4=N,original=str(D/'five'),source_count=len(files))
def prepare():
    os.umask(0o077)
    assert not (H/'five').exists() and free() and not (L/'launched').exists()
    L.mkdir(exist_ok=True)
    assert not L.is_symlink()
    for k,v in prior['files'].items():
        assert sha(k)==v,k
    for k,v in assembly.items():
        p=P(k)
        if not p.is_relative_to(O):continue
        rel=p.relative_to(O)
        if p.name in ('campaign.json','retained.json','delta.json','pair-check.mjs') or rel.parts[0] in ['native','v3']:continue
        src=D/'five'/rel
        assert sha(src)==v,src
        blob=src.read_bytes()
        if str(rel) in ('engine.py','adapter.py','native-loader.mjs'):
            assert OLD.encode() in blob
            blob=blob.replace(OLD.encode(),N.encode())
            if str(rel)=='native-loader.mjs':
                assert blob.count(b'native?44:45')==1
                blob=blob.replace(b'native?44:45',('native?%d:45'%len(files)).encode())
        copy(L/rel,blob)
    for n in ('binding.json','evolved11.json','app_ready.json','gym_ready.json','gym_manifest.json','all.json','gym_plan.json','pilot-exclusions.json','delta2_evo/deployment/prep.gitconfig'):
        if (D/'five'/n).is_file():copy(L/n,(D/'five'/n).read_bytes())
    for n in ['venv','assets','projects']:
        dest=(D/'five'/n).resolve(strict=True)
        assert dest==B/'delta2-evo-pilot-20261214'/n
        if not (L/n).exists():(L/n).symlink_to(dest)
        assert (L/n).resolve()==dest
    for n in ['runs','offline','logs']:(L/n).mkdir(exist_ok=True)
    with tarfile.open(H/'src.tar.gz','r:gz') as tar:
        entries=tar.getmembers()
        assert len(entries)==len(files)+1 and {e.name for e in entries}==set(files)|{'index.json'}
        for entry in entries:
            assert entry.isfile() and entry.size<3000000
            blob=tar.extractfile(entry).read()
            if entry.name=='index.json':
                assert json.loads(blob)==files
                continue
            assert hashlib.sha256(blob).hexdigest()==files[entry.name]
            copy(L/'native'/entry.name,blob)
    assert files=={f.name:sha(f) for f in (L/'native').iterdir()}
    copy(L/'campaign.json',json.dumps(cfg,indent=2).encode())
    os.chdir(L)
    sys.path[:0]=[str(L),str(L/'ops'),str(L/'finish'),str(F),str(F/'repair'),str(W),str(H),str(D)]
    print('STAGED',N,len(files),'modules',flush=True)
