"""Add the historical unknown-usage count; runtime source and tests are unchanged."""
from pathlib import Path
import base64,hashlib,io,json,subprocess,zipfile
R=Path(__file__).resolve().parent;P=R.parents[1];archive=P.parent/'T-HLD-0.5.1.zip'
before=archive.read_bytes();(R/'initial-package.zip').open('xb').write(before)
allowed=['T-HLD/README.md','T-HLD/maintenance/20261201-v05-root-cause/REPORT.md','T-HLD/maintenance/20261201-v05-root-cause/comparison.json']
with zipfile.ZipFile(io.BytesIO(before)) as z:files={n:z.read(n) for n in z.namelist()}
for name in allowed:files[name]=(P/Path(name).relative_to('T-HLD')).read_bytes()
with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
 for name,data in files.items():z.writestr(name,data)
expected=hashlib.sha256(archive.read_bytes()).hexdigest()
code=r'''
from pathlib import Path
import hashlib,io,json,sys,tarfile,zipfile
r=Path('/mnt/data3/surf3/t-hld-repair051-20261201');assert (r/'USER-STOP').exists()
proof=json.loads((r/'REPAIR-READY.json').read_text());old=(r/'T-HLD-0.5.1.zip').read_bytes();data=sys.stdin.buffer.read()
assert hashlib.sha256(old).hexdigest()==proof['package_sha256']
assert hashlib.sha256(data).hexdigest()==EXPECTED
with zipfile.ZipFile(io.BytesIO(old)) as a,zipfile.ZipFile(io.BytesIO(data)) as b:
 assert set(a.namelist())==set(b.namelist())
 assert all(a.read(n)==b.read(n) for n in a.namelist() if n not in ALLOWED)
 for name in ALLOWED:
  p=r/name;p.with_name(p.name+'.initial').write_bytes(p.read_bytes());p.write_bytes(b.read(name))
(r/'T-HLD-0.5.1-initial.zip').write_bytes(old);(r/'T-HLD-0.5.1.zip').write_bytes(data)
(r/'runtime.tar.gz').rename(r/'runtime.initial.tar.gz')
# Amend README bytes in the prepared runtime; preserve every other member.
with tarfile.open(r/'runtime.initial.tar.gz') as src,tarfile.open(r/'runtime.tar.gz','w:gz') as dst:
 for member in src:
  if member.name=='thld/README.md':
   doc=(r/'T-HLD/README.md').read_bytes();member.size=len(doc);dst.addfile(member,io.BytesIO(doc))
  else:dst.addfile(member,src.extractfile(member) if member.isfile() else None)
proof['initial_package_sha256']=proof['package_sha256'];proof['initial_runtime_sha256']=proof['runtime_sha256']
proof.update(package_sha256=EXPECTED,runtime_sha256=hashlib.sha256((r/'runtime.tar.gz').read_bytes()).hexdigest(),
 hld_unknown_usage_requests=13,documentation_amendment='Known-token comparison; T-HLD unknown2 / historical HLD unknown13. Runtime sources and 79-test receipt unchanged.')
(r/'REPAIR-READY.json').write_text(json.dumps(proof,indent=2));print(json.dumps(proof))
'''
source='EXPECTED='+repr(expected)+'\nALLOWED='+repr(allowed)+'\n'+code
cmd='python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode(source.encode()).decode()+'\'))"'
p=subprocess.run(['ssh','-T','-o','BatchMode=yes','surf3-new',cmd],input=archive.read_bytes(),capture_output=True,timeout=180)
if p.returncode:raise RuntimeError(p.stderr.decode(errors='replace')[-2000:])
receipt=json.loads(p.stdout);(R/'STAGED.json').write_text(json.dumps(receipt,indent=2))
print(json.dumps({k:v for k,v in receipt.items() if k!='source_hashes'}))
