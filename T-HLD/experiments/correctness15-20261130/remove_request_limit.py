from pathlib import Path
import hashlib,io,json,os,shutil,tarfile,time
R=Path('/mnt/data3/surf3/t-hld-correctness15-20261130')
assert not (R/'request-limit-removed.json').exists()
source=json.loads((R/'no-request-limit-source.json').read_text())
backup=R/'before-remove-request-limit';backup.mkdir()
for n in ['runtime.tar.gz','ready.json']:shutil.copy2(R/n,backup/n)
with tarfile.open(R/'runtime.tar.gz') as old,tarfile.open(R/'runtime.next.tar.gz','w:gz') as new:
 for m in old:
  if m.name=='thld/src/dsh.mjs':data=source['dsh.mjs'].encode()
  elif m.name=='thld-entry.mjs':
   text=old.extractfile(m).read().decode();assert 'maxRequests:400,' in text
   data=text.replace('maxRequests:400,','').encode()
  else:new.addfile(m,old.extractfile(m) if m.isfile() else None);continue
  m.size=len(data);new.addfile(m,io.BytesIO(data))
with tarfile.open(R/'runtime.next.tar.gz') as t:
 assert t.extractfile('thld/src/dsh.mjs').read()==source['dsh.mjs'].encode()
 assert b'maxRequests' not in t.extractfile('thld-entry.mjs').read()
os.replace(R/'runtime.next.tar.gz',R/'runtime.tar.gz')
ready=json.loads((R/'ready.json').read_text());ready['max_requests']=None
ready['source_sha256']['dsh.mjs']=hashlib.sha256(source['dsh.mjs'].encode()).hexdigest()
ready['deployment_sha256']['runtime.tar.gz']=hashlib.sha256((R/'runtime.tar.gz').read_bytes()).hexdigest()
ready['configuration_change']='Request-count limit removed by user; historical HLD had400. Other limits unchanged.'
(R/'ready.next.json').write_text(json.dumps(ready,indent=2));os.replace(R/'ready.next.json',R/'ready.json')
states=[json.loads(p.read_text()) for p in (R/'state').glob('*.json')]
receipt=dict(time=time.time(),future_launches_updated=True,existing_processes_hot_modified=False,
 existing_states=[dict(task=s['task'],phase=s['phase']) for s in states],
 runtime_sha256=ready['deployment_sha256']['runtime.tar.gz'],paid_retries=0)
(R/'request-limit-removed.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
