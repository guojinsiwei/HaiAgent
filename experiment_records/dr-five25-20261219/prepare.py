"""Fresh materialization of the two original frozen solvers on yesterday's host."""
import os,json,tarfile,hashlib,shutil,sys
from pathlib import Path as P
H=P(__file__).resolve().parent
B=H.parent
O=B/'paired-five25-repair-20261218/five'
V=B/'v3-five25-sol-20261218/five'
A=B/'tb2-gpt62sol-paired30-20261211-r2'
F=B/'delta-five-20261217'
L=H/'five'
W=B/'five25-wire6-20261218'
N='5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6'
R='64b623381cde988b4b1a21cca2ebdb3537564595a00fb72dbfa18cf0131253f9'
def read(p):return json.loads(P(p).read_bytes())
def sha(p):return hashlib.sha256(P(p).read_bytes()).hexdigest()
def digest(o):return hashlib.sha256(json.dumps(o,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def cp(p,q):
    if q.exists():assert sha(p)==sha(q),q
    else:
        q.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(p,q)
def dump(p,obj):
    if p.exists():assert read(p)==obj,p
    else:
        with p.open('x') as f:json.dump(obj,f,indent=2)
def base():
    os.umask(0o077)
    assert H==P('/mnt/data3/surf3/dr-five25-20261219') and not (L/'launched').exists()
    L.mkdir(exist_ok=True)
    check=read(O/'checked.json')['files']
    for k,v in check.items():
        p=P(k)
        if p.is_relative_to(O):
            if p.name in ('campaign.json','retained.json','delta.json') or 'v3' in p.parts:continue
            assert v==sha(p),p
            cp(p,L/p.relative_to(O))
    for n in ('binding.json','evolved11.json','app_ready.json','gym_ready.json','gym_manifest.json','all.json','gym_plan.json','pilot-exclusions.json','delta2_evo/deployment/prep.gitconfig'):
        if (O/n).is_file():cp(O/n,L/n)
    for p in (O/'plans').glob('*.json'):cp(p,L/'oldplans'/p.name)
    for n in ['venv','assets','projects']:
        dest=(O/n).resolve(strict=True)
        assert dest==B/'delta2-evo-pilot-20261214'/n
        if not (L/n).exists():(L/n).symlink_to(dest)
        assert (L/n).resolve()==dest
    for n in ['runs','logs','plans','offline']:(L/n).mkdir(exist_ok=True)
    orig={p.name:sha(p) for p in sorted((L/'native').glob('*.mjs'))}
    assert digest(orig)==N and len(orig)==44
    lock=read(H/'recuris.json')
    assert len(lock)==15 and lock['recuris-dsh/src/plugin.mjs']==R
    if not (L/'rfiles').exists():
        work=H/'arm-material'
        with tarfile.open(A/'recuris.tar.gz') as f:
            for m in f:
                if m.name not in lock:continue
                v=f.extractfile(m).read()
                assert m.isfile() and hashlib.sha256(v).hexdigest()==lock[m.name] and '..' not in P(m.name).parts
                p=work/m.name
                p.parent.mkdir(exist_ok=True,parents=True)
                p.write_bytes(v)
        assert all(sha(work/k)==v for k,v in lock.items())
        dump(work/'source.json',lock)
        work.rename(L/'rfiles')
    for k,v in lock.items():assert sha(L/'rfiles'/k)==v
    if not (H/'python').exists():
        with tarfile.open(A/'python-runtime.tar.gz') as t:
            assert all(P(m.name).parts[0]=='python' for m in t)
            t.extractall(H,filter='data')
    assert (H/'python/bin/python3').resolve().is_relative_to(H/'python')
    cfg=dict(name=H.name,delta=N,recuris=R,recuris_lock=digest(lock),worker=read(O/'campaign.json')['worker'],
             model='gpt-6.2-sol',effort='low',workers=16,api_slots=16,per_arm=8,limit_cny=50,max_requests=400,max_tools=600,
             wall=7200,pro_wall=3000,exclude_queue=True,original=str(O),zero_prefix=True)
    dump(L/'campaign.json',cfg)
    print('locked',len(orig),len(lock),cfg['worker'])
if __name__=='__main__':base()
