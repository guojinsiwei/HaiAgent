import subprocess, pathlib, tarfile, io, json, hashlib
out=pathlib.Path(__file__).parent
script=r'''
import pathlib,tarfile,sys,json,io
r=pathlib.Path('/data/share/lizh639/gui-seed-selection-20261030')
paths=[]
for sub in ['formal-environments/osworld/yz/runs/yz','environments/osworld/yz/runs/yz','control/formal']:
 for p in (r/sub).rglob('controller.json'):
  if sub=='control/formal' and '/prior-attempts/osworld/yz/' not in str(p): continue
  paths.append(p)
with tarfile.open(fileobj=sys.stdout.buffer,mode='w|gz') as t:
 for p in sorted(set(paths)):
  t.add(p,arcname=str(p.relative_to(r)))
  cfg=p.parent/'config.json'
  if cfg.exists(): t.add(cfg,arcname=str(cfg.relative_to(r)))
  listing=json.dumps([str(x.relative_to(p.parent)) for x in p.parent.iterdir()]).encode()
  i=tarfile.TarInfo(str(p.parent.relative_to(r)/'directory-list.json'));i.size=len(listing);t.addfile(i,io.BytesIO(listing))
'''
cmd=['ssh','-i','C:/Users/54177/.ssh/cubestudio_notebook','-o','IdentitiesOnly=yes','-o','BatchMode=yes','-o','ConnectTimeout=15','lizh639@172.16.156.27','python3 -']
p=subprocess.run(cmd,input=script.encode(),capture_output=True,timeout=180)
if p.returncode: raise RuntimeError(p.stderr.decode())
(out/'remote-inputs.tar.gz').write_bytes(p.stdout)
with tarfile.open(fileobj=io.BytesIO(p.stdout),mode='r:gz') as t:t.extractall(out/'remote',filter='data')
rows=[{'path':str(x.relative_to(out)),'sha256':hashlib.sha256(x.read_bytes()).hexdigest()} for x in (out/'remote').rglob('*') if x.is_file()]
(out/'remote-manifest.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
print(json.dumps({'files':len(rows),'controllers':len(list((out/'remote').rglob('controller.json'))),'archive_bytes':len(p.stdout)}))
