"""Publish one immutable Lite src/ and a continuation harness. No credentials or old queues."""
from pathlib import Path
import io, tarfile, sys, subprocess, hashlib, json
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'delta-v4d-20261227/deploy'))
from prepare import sha, serial, require, replace, derive_host, derive_worker
SRC=HERE.parents[1]/'Delta_v4D_Lite/src'
H=HERE.parent/'hard-fork-relay-20261224'
new='lite-guank5-20261228'
digest='d9b934ca2adf041e3e852b1e48c0ee68e8da114dfe6fde646482d74e2df1f741'
def content():
    files={p.name:p.read_bytes() for p in SRC.glob('*.mjs') if not p.is_symlink()}
    require(len(files)==46 and sha(serial({n:sha(b) for n,b in files.items()}))==digest,'Lite src drift')
    release=json.loads((HERE.parent/'delta-v4d-lite-20261227/delta-v4d-lite-rc1.json').read_bytes())
    require(release['source']==digest and all(release['files']['src/'+n]==sha(b) for n,b in files.items()),'release drift')
    data={'src/'+n:b for n,b in files.items()}
    originals={}
    for name in 'host.py worker.mjs conditions.mjs settings200.py relay_tb.py route.yml mixed_tb.py mixed_ants.py mixed_app.py fork_gate.py limit200.py infra_tb.py points_mix.py'.split():
        data[name]=(H/name).read_bytes().replace(b'\r\n',b'\n')
        originals[name]=sha(data[name])
    s=derive_host(data['host.py'],digest,len(files)).decode()
    s=replace(s,'ROOT / "v4d-controller-20261227" / "src"','HERE / "src"')
    data['host.py']=replace(s,'==TEMPS[arm]',"==TEMPS[task]").encode()
    w=derive_worker(data['worker.mjs'],digest,len(files)).decode()
    w=replace(w,"solverTemperature:temperature(arm,'solver')","solverTemperature:job.solver_temperature")
    data['worker.mjs']=replace(w,"branchSeed:sha(job.id)","branchSeed:sha(job.seedJob)").encode()
    s=data['settings200.py'].decode()
    s=replace(s,"TEMPS={'delta_v4':1.0,'high':1.2,'rb':0.8}",
              "TEMPS={'cancel-async-tasks':1.,'large-scale-text-editing':1.,'circuit-fibsqrt':1.,'cs61_fa24_hog':1.,'b6d1104_1':1.2}")
    data['settings200.py']=replace(s,'ARMS=tuple(TEMPS)',"ARMS=('delta_v4',)").encode()
    s=replace(data['fork_gate.py'].decode(),"TEMPS[job['arm']]","TEMPS[job['task']]")
    data['fork_gate.py']=replace(s,"job['arm'] in ARMS and","job['arm'] in ARMS and job['solver_temperature']==TEMPS[job['task']] and").encode()
    s=replace(data['relay_tb.py'].decode(),"row.update(route=proof)","""_check(proof['peer']=='offline-peer-10.invalid' and all(x['country']=='GB' and
                   x['city']=='London' and x['ip']==proof['peer'] for x in proof['origins']), 'unexpected CDN')
            row.update(route=proof,method='Delta v4D Lite')""")
    data['relay_tb.py']=s.encode()
    data['parent-files.json']=serial(originals)
    for name in ['lite.py','report.py']:
        data[name]=(HERE/name).read_bytes().replace(b'\r\n',b'\n')
    for n,b in data.items():
        if n.endswith('.py'):compile(b,n,'exec')
    return data

if __name__=='__main__':
    data=content()
    data['release.json']=serial({n:sha(b) for n,b in data.items()})
    print('release',sha(data['release.json']),len(data),'files',flush=True)
    if sys.argv[1:]==['check']:sys.exit(0)
    require(sys.argv[1:]==['stage'] and HERE.name==new,'mode')
    blob=io.BytesIO()
    with tarfile.open(fileobj=blob,mode='w:gz') as tar:
        for n,b in data.items():
            info=tarfile.TarInfo(n)
            info.mode=0o600
            info.size=len(b)
            tar.addfile(info,io.BytesIO(b))
    subprocess.run(['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12','research-host.invalid',
        'umask 077 && cd /EXAMPLE_WORKSPACE/motivation-classics-20261220 && mkdir '+new+
        ' && cd '+new+' && tar -xzf - && sha256sum release.json'],input=blob.getvalue(),check=True)
