import pathlib,subprocess,tarfile,io,json,hashlib
R=pathlib.Path(__file__).parent
script=r'''
import pathlib,sys,tarfile,io,json,hashlib
r=pathlib.Path('/data/share/lizh639/gui-seed-selection-20261030/context-v03-quality-20261103-a')
assert (r/'live-summary.json').exists(),'live work not completed'
paths=[]
for sub in ['fixtures','preflight','validate','live','shared','repeat']:
 if (r/sub).exists():paths += [p for p in (r/sub).rglob('*') if p.is_file()]
paths += [p for p in r.iterdir() if p.is_file() and p.suffix in ['.py','.mjs','.json','.txt','.log']]
paths += list((r/'capture').glob('*/capture-status.json'))
manifest=[{'path':str(p.relative_to(r)),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(set(paths))]
with tarfile.open(fileobj=sys.stdout.buffer,mode='w|gz') as t:
 for p in sorted(set(paths)):t.add(p,arcname=str(p.relative_to(r)))
 b=json.dumps(manifest,indent=2).encode();i=tarfile.TarInfo('archive-manifest.json');i.size=len(b);t.addfile(i,io.BytesIO(b))
'''
cmd=['ssh','-i','C:/Users/54177/.ssh/cubestudio_notebook','-o','IdentitiesOnly=yes','-o','BatchMode=yes','-o','ConnectTimeout=15','lizh639@172.16.156.27','python3 -']
p=subprocess.run(cmd,input=script.encode(),capture_output=True,timeout=180)
if p.returncode:raise RuntimeError(p.stderr.decode())
(R/'results-evidence.tar.gz').write_bytes(p.stdout)
out=R/'results-evidence';out.mkdir(exist_ok=False)
with tarfile.open(fileobj=io.BytesIO(p.stdout),mode='r:gz') as t:t.extractall(out,filter='data')
manifest=json.loads((out/'archive-manifest.json').read_text())
for row in manifest:assert hashlib.sha256((out/row['path']).read_bytes()).hexdigest()==row['sha256']
print(json.dumps({'files_verified':len(manifest),'archive_bytes':len(p.stdout)}))
