"""Offline visibility check for the exact 20 immutable SWE-Gym image IDs. No network, pulls or host files mounted."""
import os,sys,json,re,subprocess,concurrent.futures
from pathlib import Path
p=json.loads(Path('design.json').read_bytes())
assert p['id']=='036bf6fe566f69ef80c3bd8eb50a98d996d64d7c5af1a21c23945ab965fb462b'
assert os.getuid()!=0
probe=r"""
import os,sys,json,re
proj=sys.argv[1]
pkgs={'conan':['conan','conans'],'mypy':['mypy','mypyc']}.get(proj,[proj])
rx=re.compile(r'^(?:'+'|'.join(pkgs)+r')(?:[-_][0-9]|\.|$)',re.I)
dirs=[];archives=[];meta=[];git=[];other=[];count=0
for root,ds,fs in os.walk('/',followlinks=False):
 if root=='/':
  ds[:]=[d for d in ds if d not in ('proc','run','dev','sys','testbed','audit')]
 if os.path.basename(root)=='.git':git.append(root)
 if root.startswith(('/opt/miniconda3/pkgs','/testbed/')):ds[:]=[];continue
 for d in ds:
  if rx.search(d):
   path=os.path.join(root,d)
   if d.endswith(('.dist-info','.egg-info')):meta.append(path)
   elif os.path.islink(path) or os.path.isfile(path+'/__init__.py') or os.path.isfile(os.path.join(path,'setup.py')) or os.path.isfile(os.path.join(path,proj,'__init__.py')):dirs.append([path,os.path.realpath(path)])
 for f in fs:
  if rx.search(f):
   path=os.path.join(root,f)
   if f.endswith(('.whl','.zip','.tar.bz2','.tar.gz','.egg','.conda','.tar.xz')):archives.append(path)
   elif f.endswith(('.egg-link','.pth')):meta.append(path)
  if f in ('gold.patch','test.patch','test_patch.diff','model.patch','instance.json','eval.sh','test_patch.txt','swebench.patch','solution.patch','gold.diff'):other.append(os.path.join(root,f))
 count+=1
print(json.dumps(dict(no_network=True,cache_empty=not os.listdir('/opt/miniconda3/pkgs'),masked_tree=not os.listdir('/testbed'),dirs=dirs[:12],archives=archives[:8],refs=git[:6],packages=meta[:14],candidate_files=other[:8],dir_count=count)))
"""
def check(pt):
 img=pt['image'];task=pt['task'];proj=task.split('__')[1].split('-')[0].lower()
 assert re.fullmatch('sha256:[0-9a-f]{64}',img) and re.fullmatch('[a-z]+',proj)
 cmd=['docker','run','--rm','--pull','never','-i','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user',f'{os.getuid()}:{os.getgid()}','--memory','384m','--pids-limit','48','--cpus','0.75','--log-driver','none','-w','/','--tmpfs','/testbed:ro,nosuid,nodev,noexec,size=1m','--tmpfs','/opt/miniconda3/pkgs:ro,nosuid,nodev,noexec,size=1m','--entrypoint','/opt/miniconda3/envs/testbed/bin/python',img,'-I','-B','-S','-',proj]
 out=subprocess.run(cmd,input=probe,capture_output=True,text=True,timeout=75)
 if out.returncode:return dict(task=task,image=img,error=out.stderr[:240])
 return dict(task=task,image=img,**json.loads(out.stdout))
with concurrent.futures.ThreadPoolExecutor(2)as ex:
 for x in ex.map(check,p['points']):print(json.dumps(x),flush=True)
