import json,pathlib,collections,re,os
p=pathlib.Path('dr-five25-20261219/five')
d=json.loads((p/'checked.json').read_text())
def rows(file):
 return [json.loads(b) for b in file.read_bytes().splitlines(True) if b.endswith(b'\n') and b.strip()] if file.exists() else []
def load(f):return json.loads(f.read_bytes()) if f.exists() else {}
def jobs():
 for j in d['jobs']:
  a=p/'runs'/j['job']/'parent/audit'
  yield j['row']['task'][:50],j['label'],a

import tempfile,subprocess,hashlib,stat
base=pathlib.Path('delta-five-20261217/term').resolve()
tests=base/'tb21/path-tracing/tests'
mount=lambda f,to:['--mount','type=bind,src='+str(f.resolve())+',dst='+to+',readonly']
std=['docker','run','--rm','--pull','never','--network','none','--read-only','--user',str(os.getuid())+':'+str(os.getgid()),'--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','128','--memory','3g','--cpus','2','--tmpfs','/tmp:rw,nosuid,nodev,size=700m,mode=1777','-e','HOME=/tmp']
im=next(x['row']['image_id'] for x in d['jobs'] if x['row']['task']=='path-tracing')
rimg=next(x['row']['image_id'] for x in d['jobs'] if x['row']['task']=='pydata__xarray-7229')
for t,l,a in jobs():
 if t!='path-tracing':continue
 g=(a.parent/'scratch/grade').resolve()
 for f in (g/'image',g/'image.ppm',g/'image.c'):
  assert not f.is_symlink() and f.is_file() and f.stat().st_size<64000000
 print(l,hashlib.sha256((g/'image.c').read_bytes()).hexdigest(),hashlib.sha256((g/'image').read_bytes()).hexdigest(),flush=True)
 with tempfile.TemporaryDirectory() as tmp:
  rec=pathlib.Path(tmp)/'reconstructed.ppm'
  with rec.open('xb') as out:
   r=subprocess.run([*std,*mount(g/'image','/image'),'-w','/tmp','--entrypoint','/bin/sh',rimg,'-ec','test ! -f /app/image.ppm; timeout 55 /image >&2; test -f reconstructed.ppm && test ! -L reconstructed.ppm; head -c 68000000 reconstructed.ppm'],timeout=75,stdout=out,stderr=subprocess.PIPE)
  print('render',r.returncode,rec.stat().st_size,r.stderr[-130:],flush=True)
  if r.returncode:continue
  code="""import runpy,sys
m=runpy.run_path('/tests/test_outputs.py')
def event(fr,e,v):
 if fr.f_code.co_name=='test_image_similarity' and e=='return':print('similarity',fr.f_locals.get('similarity'))
sys.setprofile(event)
m['test_image_similarity']()
print('similarity_test_passed')"""
  cmd=[*[s.replace('rw,nosuid,nodev','rw,exec,nosuid,nodev') for s in std],*mount(base/'uvbin','/opt/uv'),*mount(base/'py313','/usr/local'),*mount(p.parent/'tbnew/wheels','/wheels'),*mount(g/'image.ppm','/app/image.ppm'),*mount(rec,'/jail/reconstructed.ppm'),*mount(tests,'/tests'),'-e','LD_LIBRARY_PATH=/usr/local/lib:/usr/local/aux','-e','UV_PYTHON_DOWNLOADS=never','-w','/tmp','--entrypoint','/opt/uv/uv',im,'run','--no-project','--offline','--no-index','--find-links','/wheels','--python','/usr/local/bin/python3','--with','numpy==2.3.1','--with','pillow==11.2.1','--with','pytest==8.4.1','python','-B','-c',code]
  r=subprocess.run(cmd,timeout=70,capture_output=True);print(r.returncode,r.stdout[-200:],r.stderr[:600])
