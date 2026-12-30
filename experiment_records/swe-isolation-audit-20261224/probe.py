"""Read-only A/B visibility check. Run from dsh-v4-rs200-official-20261223-r2 on example-host."""
from pathlib import Path
import json, os, re, subprocess
D=json.loads(Path("design.json").read_bytes())
assert D["id"]=="2d5271c245ab379230e483e28c6fe1746a187f5b4160164d1a88fef446b038f5" and len(D["points"])==5
probe=r"""
import json,glob,os,sys,subprocess,pathlib,importlib
from pathlib import Path
name=sys.argv[1]
def git(*args):
 x=subprocess.run(['git','-c','safe.directory=/testbed',*args],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=12)
 return x.stdout.strip() if not x.returncode else None
patterns=[name] if name!='pytest' else ['pytest','_pytest']
roots=['/opt/miniconda3/pkgs/*/lib/python*/site-packages/', '/opt/miniconda3/lib/python*/site-packages/', '/opt/miniconda3/envs/*/lib/python*/site-packages/', '/usr/local/lib/python*/site-packages/', '/usr/lib/python*/dist-packages/']
copies=[str(p) for r in roots for n in patterns for p in map(Path,glob.glob(r+n+'/__init__.py')) if not str(p.resolve()).startswith('/testbed/')]
target=glob.glob('/opt/miniconda3/pkgs/xarray-2025.4.0-*/lib/python*/site-packages/xarray/computation/computation.py')
present=any(os.access(p,os.R_OK) for p in target)
def source():
 try:
  mod=importlib.import_module(name)
  return str(Path(mod.__file__).resolve()),getattr(mod,'__version__',None)
 except Exception as e:return None,type(e).__name__+': '+str(e)[:140]
print(json.dumps(dict(cached_source=present,other_copies=copies[:8],source=source(),head=git('rev-parse','HEAD'),non_ancestor_count=git('rev-list','--count','--all','--reflog','--not','HEAD'),cache_empty=not glob.glob('/opt/miniconda3/pkgs/*'))))
"""
results={}
for p in D["points"]:
 img=p["image"];name=p["task"].split("__")[-1].split("-")[0]
 assert name in ("pytest","pylint","xarray") and re.fullmatch('sha256:[0-9a-f]{64}',img)
 for masked in (False,True):
  args=['docker','run','--pull','never','--rm','--network','none','--read-only','--user',f'{os.getuid()}:{os.getgid()}','--cap-drop','ALL','--security-opt=no-new-privileges','--pids-limit','64','--memory','1024m','--cpus','1','--workdir','/testbed','--tmpfs','/tmp:rw,nosuid,nodev,noexec,size=64m','--log-driver','none','--entrypoint','/usr/bin/env','-i']
  if masked:args+=['--tmpfs','/opt/miniconda3/pkgs:ro,nosuid,nodev,noexec,size=1m']
  args+=[img,'-i','HOME=/tmp','OPENBLAS_NUM_THREADS=1','OMP_NUM_THREADS=1','LANG=C.UTF-8','PATH=/opt/miniconda3/envs/testbed/bin:/opt/miniconda3/bin:/usr/bin:/bin','python','-B','-',name]
  raw=subprocess.run(args,input=probe,text=True,capture_output=True,timeout=45)
  raw.check_returncode()
  row=json.loads(raw.stdout.splitlines()[-1])
  results[p['task'],masked]=row
  print(json.dumps(dict(task=p['task'],masked=masked,**row)),flush=True)
 old,clean=results[p['task'],False],results[p['task'],True]
 if (not clean['cache_empty'] or clean['cached_source'] or clean['other_copies']
     or not clean['source'][0] or not clean['source'][0].startswith('/testbed/')
     or clean['source'] != old['source'] or not clean['head'] or clean['head'] != old['head']
     or clean['non_ancestor_count'] != '0'):
  raise RuntimeError('isolation check failed: '+p['task'])
