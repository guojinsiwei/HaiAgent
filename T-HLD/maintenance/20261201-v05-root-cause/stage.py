"""Stage the reviewed repair on surf3, under USER-STOP; never create a task queue."""
from pathlib import Path
import base64,hashlib,json,subprocess,zipfile
R=Path(__file__).resolve().parent
P=R.parents[1]
proof=json.loads((P/'verification/offline.json').read_text())
package=json.loads((P/'package.json').read_text())
version=package['version'];tests=proof['passed']
assert proof['version']==version and tests==proof['tests'] and tests>=79 and proof['failed']==0
for path,digest in proof['sourceHashes'].items():assert hashlib.sha256((P/path).read_bytes()).hexdigest()==digest,path
paths={P/'package.json'}
for name in package['files']:
 p=P/name
 assert p.exists(),p
 paths.update(x for x in p.rglob('*') if x.is_file()) if p.is_dir() else paths.add(p)
archive=P.parent/f'T-HLD-{version}.zip'
with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED) as z:
 for path in sorted(paths):z.write(path,'T-HLD/'+path.relative_to(P).as_posix())
digest=hashlib.sha256(archive.read_bytes()).hexdigest()
remote=r'''
from pathlib import Path
import hashlib,io,json,os,socket,subprocess,sys,tarfile,zipfile
assert socket.gethostname()=='l20-G8600-V7'
data=sys.stdin.buffer.read();assert hashlib.sha256(data).hexdigest()==EXPECTED
r=Path('/mnt/data3/surf3/t-hld-repair'+VERSION.replace('.','')+'-20261201');r.mkdir()
(r/'USER-STOP').write_text('Staged repair only. No task queue or paid model calls. Old attempts remain unchanged.\n')
(r/('T-HLD-'+VERSION+'.zip')).write_bytes(data)
with zipfile.ZipFile(io.BytesIO(data)) as z:
 for n in z.namelist():
  p=Path(n);assert p.parts[0]=='T-HLD' and not p.is_absolute() and '..' not in p.parts
 z.extractall(r)
p=r/'T-HLD'
deps=Path('/mnt/data3/surf3/t-hld-repair05-20261130/T-HLD/node_modules');assert deps.is_dir()
(p/'node_modules').symlink_to(deps,target_is_directory=True)
node=Path('/mnt/data3/surf3/t-hld-correctness15-20261130/offline-runtime/node/bin/node');assert node.is_file()
env=dict(os.environ,PATH=str(node.parent)+':'+os.environ['PATH'])
with (r/'linux-verification.log').open('x') as log:
 run=subprocess.run([str(node),'scripts/verify.mjs'],cwd=p,env=env,stdout=log,stderr=log,timeout=180)
assert run.returncode==0,'Linux verification failed; retained log, no deployment ready receipt'
v=json.loads((p/'verification/offline.json').read_text());assert v['version']==VERSION and v['passed']==TESTS and v['failed']==0
for name,h in v['sourceHashes'].items():assert hashlib.sha256((p/name).read_bytes()).hexdigest()==h
# Assemble only runtime/public dependency files; audit transcripts never enter it.
with tarfile.open(r/'runtime.tar.gz','w:gz',dereference=True) as t:
 for f in p.iterdir():
  if f.name=='maintenance':continue
  t.add(f,arcname='thld/'+f.name)
 t.add(node,arcname='node/bin/node')
 t.add(p/'maintenance/20261130-stop-audit/runtime-entry.mjs',arcname='thld-entry.mjs')
with tarfile.open(r/'runtime.tar.gz') as t:
 assert not any('/maintenance/' in n or 'deep-hld' in n or 'deep-new' in n for n in t.getnames())
 assert ("version:'T-HLD-"+VERSION+"'") in t.extractfile('thld-entry.mjs').read().decode()
receipt=dict(version=VERSION,root=str(r),stopped=True,queue_created=False,model_calls=0,linux_tests=v['passed'],
 package_sha256=EXPECTED,runtime_sha256=hashlib.sha256((r/'runtime.tar.gz').read_bytes()).hexdigest(),
 source_hashes=v['sourceHashes'],empirical_improvement_verified=False)
(r/'REPAIR-READY.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
'''
code='EXPECTED='+repr(digest)+'\nVERSION='+repr(version)+'\nTESTS='+repr(tests)+'\n'+remote
cmd='python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode(code.encode()).decode()+'\'))"'
run=subprocess.run(['ssh','-T','-o','BatchMode=yes','surf3-new',cmd],input=archive.read_bytes(),capture_output=True,timeout=300)
if run.returncode:raise RuntimeError(run.stderr.decode(errors='replace')[-2000:])
receipt=json.loads(run.stdout)
(R/f'STAGED-{version}.json').write_text(json.dumps(receipt,indent=2))
print(json.dumps({k:v for k,v in receipt.items() if k!='source_hashes'}))
