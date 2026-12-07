"""Stop only seven explicitly inventoried historical owned VMs; retain data."""
from pathlib import Path
import datetime,gzip,json,os,re,subprocess,time
P=Path('/data/share/lizh639');D=P/'owned-io-diagnosis-20261030'
allowed={'suz-sem50-os-cf3e1be15c544a55','suz-sem50-os-26df7a0b185945f5','suz-sem50-os-b48a4904cc014cc8','suz-sem50-os-99bc7f5cf1f04908','trusting_lichterman','dazzling_ardinghelli','boring_payne'}
items=json.loads((D/'suspected-orphans.json').read_text());assert len(items)==7
inactive_roots=[P/'gui-methods-3x80-20261026/opencua-r1',P/'gui-methods-os-r13-20261028/opencua-r1',P/'opencua-baseline-516-20261026/osworld',P/'opencua-baseline-516-20261026/osworld-repair1']
def live_scripts():
 scripts=[]
 for q in Path('/proc').iterdir():
  if not q.name.isdigit():continue
  try:
   if q.stat().st_uid!=os.getuid():continue
   scripts.extend(a.decode() for a in (q/'cmdline').read_bytes().split(b'\0') if a.startswith(str(P).encode()+b'/') and a.endswith(b'.py'))
  except OSError:pass
 return scripts
def inspect(ident):
 r=subprocess.run(['docker','inspect',ident],capture_output=True,text=True,timeout=20);assert r.returncode==0;return json.loads(r.stdout)[0]
receipts=[];start=time.time()
for item in items:
 x=inspect(item['id']);name=x['Name'].lstrip('/');assert name in allowed and x['Config']['Labels']['owner']=='lizh639'
 assert x['State']['Status']=='running'
 created=datetime.datetime.fromisoformat(x['Created'].replace('Z','+00:00'));assert (datetime.datetime.now(datetime.timezone.utc)-created).total_seconds()>48*3600
 assert not any(Path(script).is_relative_to(root) for script in live_scripts() for root in inactive_roots),'Historical root has active worker; stop vetoed'
 ports={int(z['HostPort']) for v in x['NetworkSettings']['Ports'].values() if v for z in v}
 connections=subprocess.run(['ss','-tn'],capture_output=True,text=True,timeout=10).stdout.splitlines()
 assert not any(line.startswith('ESTAB') and any(line.split()[i].endswith(':'+str(port)) for i in [3,4] for port in ports) for line in connections),'Live TCP client; stop vetoed'
 archive=D/'orphan-vm-archives'/x['Id'];archive.mkdir(parents=True,exist_ok=True)
 safe=dict(id=x['Id'],name=x['Name'],created=x['Created'],state=x['State'],labels=x['Config']['Labels'],mounts=x['Mounts'],ports=x['NetworkSettings']['Ports'])
 (archive/'before.json').write_text(json.dumps(safe,indent=2))
 with gzip.open(archive/'container.log.gz','wb') as output:
  logs=subprocess.run(['docker','logs','--timestamps',x['Id']],capture_output=True,timeout=30);assert logs.returncode==0
  output.write(logs.stdout);output.write(logs.stderr)
 r=subprocess.run(['docker','stop','--time','20',x['Id']],capture_output=True,text=True,timeout=40)
 after=inspect(x['Id']);assert not after['State']['Running'],r.stderr
 receipts.append(dict(id=x['Id'],name=x['Name'],state=after['State']['Status'],exit_code=after['State']['ExitCode'],stopped_at=time.time(),logs_archived=True,volumes_retained=True,container_retained=True))
 (D/'orphan-stop-receipt.json').write_text(json.dumps(dict(started=start,time=time.time(),stopped=receipts,only_owner='lizh639',all_active_workers_preserved=True),indent=2))
 print('Stopped historical unused VM',name,flush=True)
print('DONE',len(receipts),flush=True)
