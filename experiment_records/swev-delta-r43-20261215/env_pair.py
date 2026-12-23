"""Run the unmodified, frozen SWE-Verified verifier in a fresh grader, separate from solve."""
from pathlib import Path
import hashlib, json, os, re, subprocess as sp, sys, time, uuid, contextlib, importlib.util
from concurrent.futures import ThreadPoolExecutor
from delta2_evo.datasets.host import bind, image_id, isolated

ROOT = Path(__file__).resolve().parent
DATA = ROOT.parent
RUNTIME = ROOT/'parser'
READ = lambda p: json.loads(p.read_bytes())
def save(path, obj):
    tmp = path.with_suffix('.'+uuid.uuid4().hex)
    tmp.write_text(json.dumps(obj, ensure_ascii=False,indent=2))
    tmp.replace(path)

def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()
def public(row):
    t = row['task']
    return (DATA/'swev-fourway-25-1207-data/selected' if row['batch']==25 else
            DATA/'tb2-pairfill-1208/sweplus10/original') / t

def materialize(row):
    t=row['task']
    if not re.fullmatch(r'[a-z0-9-]+__[a-z0-9-]+',t):raise ValueError(t)
    src=public(row)
    refs=READ(ROOT/'hashes.json')[t]
    if not all(sha(src/k)==v for k,v in refs.items()):raise ValueError('material drift: '+t)
    tag='swev%d-frozen.local/%s:2026120%d'%(row['batch'],t.replace('__','-'),7 if row['batch']==25 else 8)
    return dict(row,files=refs,tag=tag,image=image_id(tag))

@contextlib.contextmanager
def verifier_proxy():
    # Reuse the historical dependency allowlist only in the separate grading container.
    path=DATA/'tb2-harbor-swe-verified-35-surf-gpt-03-1208-align1208/surf3_sidecar.py'
    spec=importlib.util.spec_from_file_location('sv_verifier',path)
    proxy=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(proxy)
    network='sv43-v-'+uuid.uuid4().hex[:18]
    sp.run(['docker','network','create','--internal',network],check=True,capture_output=True)
    try:
        with proxy.sidecar(network,'verifier') as peer:
            yield network,'http://'+peer+':28479'
    finally:
        sp.run(['docker','network','rm',network],timeout=40,check=True,capture_output=True)

def container(row, args, script, timeout=200, log=None, extra=(),network='none'):
    name='sv43-'+uuid.uuid4().hex[:16]
    cmd=['docker','run','--pull','never','--rm','--init','--name',name,'--network',network,
         '--cpus','1','--memory','4g','--security-opt','no-new-privileges',
         *args,'--entrypoint','/bin/bash',row['image'],'-ec',script,'env',*extra]
    try:
        return sp.run(cmd,stdout=log or sp.PIPE,stderr=sp.STDOUT,timeout=timeout)
    except sp.TimeoutExpired:
        sp.run(['docker','stop','-t','5',name],timeout=30,capture_output=True)
        raise

def grade(row,place,patch=None):
    if materialize(row)!=row:raise RuntimeError('changed pin')
    v=place/'verifier';v.mkdir()
    env=['--pids-limit','512','-w','/testbed',
         *bind(public(row)/'tests','/tests'),*bind(v,'/logs/verifier',False),
         *bind(RUNTIME,'/opt/paired-parser'),
         '-e','OMP_NUM_THREADS=1','-e','OPENBLAS_NUM_THREADS=1','-e','MKL_NUM_THREADS=1',
         '-e','PIP_DISABLE_PIP_VERSION_CHECK=1','-e','PIP_RETRIES=2','-e','PIP_DEFAULT_TIMEOUT=35',
         '-e','PYTHONDONTWRITEBYTECODE=1','-e','OFFICIAL_PARSER_PYTHON=/opt/paired-parser/python/bin/python3']
    script='cd /testbed\n'
    if patch and patch.stat().st_size:
        env+=bind(patch,'/opt/submitted.patch')
        script+='git apply --binary /opt/submitted.patch\n'
    script+='export BASH_ENV=/opt/paired-parser/env.sh\nexec /bin/bash /tests/test.sh'
    with (place/'test-stdout.txt').open('xb') as log, verifier_proxy() as (network,proxy):
        for k in ('http_proxy','https_proxy','HTTP_PROXY','HTTPS_PROXY'):
            env+=['-e',k+'='+proxy]
        env+=['-e','NO_PROXY=localhost,127.0.0.1,::1','-e','no_proxy=localhost,127.0.0.1,::1']
        p=container(row,env,script,timeout=3000,log=log,network=network)
    if p.returncode not in (0,1) or not (v/'report.json').is_file() or not (v/'reward.txt').is_file():
        raise RuntimeError('no valid report, exit '+str(p.returncode))
    report=READ(v/'report.json')[row['task']]
    detail=report['tests_status']
    score=(v/'reward.txt').read_text().strip()
    if type(report.get('resolved')) is not bool or score!=str(int(report['resolved'])) or p.returncode!=1-int(score):
        raise ValueError('official reward mismatch')
    raw=(place/'test-stdout.txt').read_text(errors='replace')
    if report.get('patch_successfully_applied') is not True or not any(detail['FAIL_TO_PASS'].values()):
        raise ValueError('invalid test patch or empty target')
    if re.search(r'(?m)^error: (patch failed:|.*patch does not apply|.*already exists in working directory)|^.*(?:Killed +pytest|Segmentation fault +pytest)|^ERROR collecting |^INTERNALERROR>',raw):
        raise ValueError('incomplete verification')
    counts={k:[len(v.get('success',[])),len(v.get('failure',[]))] for k,v in detail.items()}
    data=dict(id=row['task'],score=int(score),tests=counts,report=sha(v/'report.json'),image=row['image'])
    save(place/'official.json',data)
    return data

def base_test(row):
    t=row['task'];path=ROOT/'baseline'/t
    path.mkdir(parents=True)
    try:
        result=grade(row,path)
        if result['score']!=0:raise ValueError('unexpected baseline pass')
        print('baseline',t,result['tests'],flush=True)
        save(path/'ok.json',row)
    except Exception as exc:
        print('failed',t,repr(exc),flush=True)
        save(path/'error.json',dict(error=str(exc)))
if __name__=='__main__':
    os.umask(0o077)
    rows=[materialize(r) for r in READ(ROOT/'selection.json')]
    if len({r['task'] for r in rows})!=12:raise ValueError('expected 12')
    save(ROOT/'environments.json',rows)
    with ThreadPoolExecutor(5) as pool:list(pool.map(base_test,rows))
    print('BASE_CHECK_DONE')
