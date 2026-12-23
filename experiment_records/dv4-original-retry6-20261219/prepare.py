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
V=B/'v3-five25-sol-20261218/five'
def dump(p,obj):
    if p.exists():assert read(p)==obj,p
    else:
        p.parent.mkdir(parents=True,exist_ok=True)
        with p.open('x') as f:json.dump(obj,f,indent=2)
def free():
    return not any((r/f).exists() for r in (H,L) for f in ('USER-STOP','HOLD','STOP','PAID_START_HOLD'))
assert __debug__ and H==P('/mnt/data3/surf3/dv4-original-retry6-20261219')
assert sha(D/'five/checked.json')=='77baa72a958e472578dcfd3e0b9afaa41c50585ba025b665c84627e53eb3af59'
prior=read(D/'five/checked.json')
Q=B/'dv5-pair25-20261219'
old_plan=Q/'live/checked.json'
assert sha(old_plan)=='67d2fb8bfb3395b864eba81a07c52dcf813a63ae5117ed9db772e2d3f4e58f9d'
pair=read(old_plan)
assert len(pair['jobs'])==50 and len({j['row']['id'] for j in pair['jobs']})==25
assert [j['row'] for j in pair['jobs'] if j['label']=='delta_v5']==[j['row'] for j in pair['jobs'] if j['label']=='recuris']
assert sha(O/'checked.json')=='20f25079602cdcad0655554c0af588b2d450337d665e09a6eb61ab264ac4ddcd'
assembly=read(O/'checked.json')['files']
R=prior['configuration']['recuris']
bundle=os.environ.get('PAIR_SOURCE')
if bundle:
    assert re.fullmatch('[a-f0-9]{64}',bundle)
    files=read(H/'source.json')
    N=digest(files)
    assert sha(H/'source.json')==N==bundle and N not in (OLD,pair["configuration"]["delta_v5"])
    assert 'plugin.mjs' in files and len(files)>=44 and all(re.fullmatch(r'[A-Za-z0-9_.-]+\.mjs',n) and re.fullmatch(r'[a-f0-9]{64}',v) for n,v in files.items())
    L=H/('runtime-'+N[:20])
else:
    L=H/'five'
    N=OLD
    files={p.name:sha(p) for p in (D/'five/native').glob('*.mjs')}
    assert len(files)==44 and digest(files)==N
cfg=dict(prior['configuration'])
assert cfg.pop('delta')==OLD and (cfg['model'],cfg['effort'],cfg['workers'],cfg['per_arm'],cfg['api_slots'],cfg['max_tools'],cfg['limit_cny'],cfg['max_requests'])==('gpt-6.2-sol','low',16,8,16,600,50,400)
assert cfg['exclude_queue'] and cfg['zero_prefix'] and cfg['wall']==7200 and cfg['pro_wall']==3000
for k,v in cfg.items():
    if k not in ('name','original'): assert pair['configuration'][k]==v,k
cfg.update(name=H.name,original=str(Q/'live'),workers=8,source_count=len(files),delta_v4=N)
G=B/'dv4g-25-20261219/live/checked.json'
assert sha(G)=='bc51e6b537f1d7743e83d9dbc67e8beec2eb67319c22fd334c58173a7a3a8a06'
refg=read(G)
assert [j['row'] for j in refg['jobs']]==[j['row'] for j in pair['jobs'] if j['label']=='delta_v5']
if bundle:
    assert N=='d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea' and len(files)==45 and sha(B/'dv4-five25-20261219/source.json')==N
    refcfg=dict(refg['configuration'])
    assert refcfg.pop('delta_v4g')=='e73c5817690869eea787655cb561c95deba31721c86bf554c50b93a0cdbea466'
    refcfg.update(name=H.name,source_count=45,delta_v4=N)
    assert cfg==refcfg
PREV=B/'dv4-original-25-20261219/live'
FAILED={'360b232adaf4d2043309': 'gpt_stream_missing_final_receipt', '43886d261c49a9a1e45b': 'gpt_stream_missing_final_receipt', '418d6db5cd3918a974e2': 'gpt_stream_missing_final_receipt', '2a1d4dac0b471777c707': 'gpt_stream_missing_final_receipt', '1aedaf0a8709e9702a6b': 'gpt_stream_transport_error', '47c2637a1f7dee81945a': 'gpt_stream_transport_error'}
def previous():
    assert sha(PREV/'checked.json')=='c7c82b9b0a46d1528f5cba7712597542b8bafd070222a8dd956bf3273be81447'
    pp=read(PREV/'checked.json')
    assert dict(pp['configuration'],name=H.name)==cfg
    end=read(PREV/'complete.json')
    assert not end['held'] and not end['waiting'] and not end['active'] and end['errors']==FAILED
    assert len(end['done'])==25 and set(end['done'])=={j['job'] for j in pp['jobs']}
    for j in pp['jobs']:
        k=j['job']
        d=PREV/'runs'/k
        z=read(d/'outcome.json')
        a=d/'parent/audit'
        if k in FAILED:
            assert z['status']=='error' and z['reason']==FAILED[k]==read(a/'provider-stop.json')['reason']
            assert not (a/'official.json').exists()
        else:
            assert z['status']=='scored' and z['score']==read(a/'official.json')['score']
    return pp
def base():
    os.umask(0o077)
    assert not (H/'live').exists() and free() and not (L/'launched').exists()
    L.mkdir(exist_ok=True)
    assert not L.is_symlink()
    for k,v in pair['files'].items():
        assert sha(k)==v,k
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
    for n in ['runs','offline','logs','plans']:(L/n).mkdir(exist_ok=True)
    if bundle:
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
    
    else:
        for k in files:copy(L/'native'/k,(D/'five/native'/k).read_bytes())
    for p in (D/'five/oldplans').glob('*.json'):copy(L/'oldplans'/p.name,p.read_bytes())
    for n in ('recuris-loader.mjs','recuris-check.mjs','recuris.json'):
        copy(H/n,(D/n).read_bytes())
    copy(L/'pair-check.mjs',(H/'recuris-check.mjs').read_bytes())
    lock=read(H/'recuris.json')
    assert len(lock)==15 and digest(lock)==cfg['recuris_lock'] and lock['recuris-dsh/src/plugin.mjs']==R
    for k,v in lock.items():
        p=D/'five/rfiles'/k
        assert sha(p)==v
        copy(L/'rfiles'/k,p.read_bytes())
    dump(L/'rfiles/source.json',lock)
    if not (H/'python').exists():(H/'python').symlink_to(D/'python')
    assert (H/'python').resolve()==D/'python'
    dump(L/'campaign.json',cfg)
    print('STAGED',L,N,len(files),cfg['recuris_lock'],flush=True)
if __name__=='__main__':base()
