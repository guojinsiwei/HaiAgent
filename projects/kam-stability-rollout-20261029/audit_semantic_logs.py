"""Take a read-only remote snapshot of YZ logs, retaining byte hashes locally."""
from pathlib import Path
import io,json,subprocess,tarfile,hashlib
ROOT=Path(__file__).resolve().parent
remote=r'''
from pathlib import Path
import io,json,tarfile,time,hashlib,sys
N=Path('/data/share/lizh639/kam-stability-rollout-20261029')
started=time.time();files={};output=io.BytesIO()
with tarfile.open(fileobj=output,mode='w:gz') as tar:
 def add(p):
  try:data=p.read_bytes()
  except FileNotFoundError:return
  name=p.relative_to(N).as_posix();files[name]={'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data),'read_at':time.time()}
  item=tarfile.TarInfo(name);item.size=len(data);tar.addfile(item,io.BytesIO(data))
 for name in ['status.json','queue-state.json','run-display-name.json','dispatch-process.json']:add(N/name)
 for b in ['osworld','webarena_verified']:
  for d in sorted((N/'environments'/b/'runs/suz').glob('*')):
   for name in ['controller.json','agent.jsonl','mechanisms.jsonl','result.json','execution.json','worker-status.json','deployment.json','cost-ledger.jsonl']:
    add(d/name)
 data=json.dumps({'started':started,'finished':time.time(),'run_root':str(N),'files':files}).encode()
 item=tarfile.TarInfo('snapshot-manifest.json');item.size=len(data);tar.addfile(item,io.BytesIO(data))
sys.stdout.buffer.write(output.getvalue())
'''
args=['ssh','-i','C:/Users/54177/.ssh/cubestudio_notebook','-o','IdentitiesOnly=yes','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=2','-J','jumpServer','lizh639@172.16.156.27','python3 -']
result=subprocess.run(args,input=remote.encode(),capture_output=True,timeout=240,check=True)
archive=ROOT/'receipts/semantic-audit-snapshot.tar.gz';archive.write_bytes(result.stdout)
destination=ROOT/'semantic-audit-snapshot';destination.mkdir(exist_ok=False)
with tarfile.open(fileobj=io.BytesIO(result.stdout),mode='r:gz') as tar:tar.extractall(destination,filter='data')
manifest=json.loads((destination/'snapshot-manifest.json').read_text())
for name,entry in manifest['files'].items():assert hashlib.sha256((destination/name).read_bytes()).hexdigest()==entry['sha256'],name
print(json.dumps({'snapshot':str(destination),'archive_bytes':len(result.stdout),'files':len(manifest['files']),'started':manifest['started'],'finished':manifest['finished']}))
