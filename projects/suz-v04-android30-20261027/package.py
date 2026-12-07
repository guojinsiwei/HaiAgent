import pathlib,zipfile
R=pathlib.Path(__file__).resolve().parent;S=R.parent/'SUZ-planner-critic-v04'
with zipfile.ZipFile(R/'v04-deployment.zip','w',zipfile.ZIP_DEFLATED) as z:
 for base in ['src','python','config','scripts','tests','frozen-hld-v8','vendor']:
  for p in (S/base).rglob('*'):
   if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc':z.write(p,'SUZ/'+p.relative_to(S).as_posix())
 for name in ['package.json','hld-source-lock.json','upstream-lock.json']:z.write(S/name,'SUZ/'+name)
 for name in ['runtime_preflight.py','clipper_guard.py','deadline_guard.py']:z.write(R/name,name)
print(R/'v04-deployment.zip')
