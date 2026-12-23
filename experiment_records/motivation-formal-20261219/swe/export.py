"""Public source only, read-only immutable image, no user commands."""
import sys, json, subprocess as sp, hashlib, gzip, io, tarfile, os, re, pathlib, concurrent.futures
from pathlib import Path as P
HOME=P(__file__).resolve().parent
ROOT=P('/mnt/data3/surf3')
tasks=json.loads((HOME/'tasks.json').read_bytes())
def sha(b): return hashlib.sha256(b).hexdigest()
def export(task):
    pro=task in tasks['pro']
    if pro:
        tag='ghcr.io/scaleapi/swe-bench_pro-v2:'+task
        instr=tasks['pro'][task]
        wd='/app'
    else:
        tag='swev25-frozen.local/'+task.replace('__','-')+':20261207'
        instr=(ROOT/'swev-fourway-25-1207-data/selected'/task/'instruction.md').read_text()
        wd='/testbed'
    iid=sp.check_output(['docker','image','inspect','--format={{.Id}}',tag],text=True,timeout=15).strip()
    assert re.fullmatch('sha256:[0-9a-f]{64}',iid)
    target=HOME/'trees'/(iid[7:]+'.json.gz')
    if target.exists():
        obj=json.loads(gzip.decompress(target.read_bytes()))
        assert obj['image_id']==iid and obj['task']==task and obj['instruction']==instr
    else:
        cmd=['docker','run','--rm','--pull','never','--network','none','--read-only','--cap-drop','ALL','--pids-limit','64',
         '--security-opt','no-new-privileges','--memory','1g','--cpus','1','--tmpfs','/tmp:rw,nosuid,nodev,size=64m',
         '--workdir',wd,'--entrypoint','/bin/bash',iid,'--norc','--noprofile','-euc',
         """export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_OPTIONAL_LOCKS=0
git -c safe.directory="$PWD" rev-parse HEAD 'HEAD^{tree}'
git -c safe.directory="$PWD" diff --quiet HEAD -- .
git -c safe.directory="$PWD" archive HEAD -- '*.py' """]
        proc=sp.run(cmd,timeout=90,stdout=sp.PIPE,stderr=sp.PIPE)
        if proc.returncode: raise RuntimeError((task,proc.stderr[:220]))
        commit,tree,tar=proc.stdout.split(b'\n',2)
        assert re.fullmatch(b'[a-f0-9]{40}',commit) and re.fullmatch(b'[a-f0-9]{40}',tree)
        files={}
        with tarfile.open(fileobj=io.BytesIO(tar),mode='r:') as a:
            for f in a:
                path=pathlib.PurePosixPath(f.name)
                if not f.isfile() or f.size>2**20 or not f.name.endswith('.py'):continue
                if not re.fullmatch(r'[A-Za-z0-9_/.-]+',f.name) or path.is_absolute() or any(z.startswith('.') or z in {'test','tests','testing','testsuite','testdata','fixtures','docs','examples','vendor','_vendor','__pycache__','venv','third_party'} for z in path.parts):continue
                if path.name.startswith('test_') or path.name.endswith('_test.py'):continue
                files[f.name]=a.extractfile(f).read().decode('utf-8','replace')
        assert files
        obj=dict(task=task,image_id=iid,image=tag,commit=commit.decode(),tree=tree.decode(),workdir=wd,
                 benchmark='SWE-Pro' if pro else 'SWE-Verified',instruction=instr,files=files)
        raw=json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
        with target.open('xb') as file:file.write(gzip.compress(raw,compresslevel=2,mtime=0))
    print(task[:47],len(obj['files']),flush=True)
    return {**{k:v for k,v in obj.items() if k not in ('files','instruction')},'instruction_sha256':sha(instr.encode()),'sha256':sha(target.read_bytes())}
if __name__=='__main__':
    os.umask(0o077)
    (HOME/'trees').mkdir(exist_ok=True)
    items=tasks['sv']+list(tasks['pro'])
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        out=list(pool.map(export,items))
    (HOME/'environment.json').write_text(json.dumps(out,indent=2))

