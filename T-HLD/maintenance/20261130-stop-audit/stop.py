from pathlib import Path
import json,os,signal,subprocess,time
roots=[Path('/mnt/data3/surf3')/n for n in ['t-hld-correctness15-20261130','t-hld-retest2-no-request-cap-20261130']]
for r in roots:(r/'USER-STOP').write_text('User requested stop and offline repairs; do not resume.\n')
owned=[]
for p in Path('/proc').iterdir():
 if not p.name.isdigit():continue
 try:
  args=(p/'cmdline').read_bytes().split(b'\0');decoded=[s.decode(errors='replace') for s in args]
  if any(str(r/n) in decoded for r in roots for n in ['coordinator.py','entry_harbor.py','worker.py']):
   owned.append(dict(pid=int(p.name),start=(p/'stat').read_text().split()[21],args=decoded))
 except (OSError,IndexError):pass
for row in owned:
 if any(s.endswith('/coordinator.py') for s in row['args']):os.kill(row['pid'],signal.SIGTERM)
for row in owned:
 if any(s.endswith('/entry_harbor.py') for s in row['args']):
  try:os.kill(row['pid'],signal.SIGINT)
  except ProcessLookupError:pass
ids=subprocess.check_output(['docker','ps','-q']).decode().split();containers=[]
if ids:
 for d in json.loads(subprocess.check_output(['docker','inspect',*ids])):
  locations=[m.get('Source','') for m in d.get('Mounts',[])]+list((d['Config'].get('Labels') or {}).values())
  if any(any(str(r)+'/' in loc for r in roots) for loc in locations):containers.append(d['Id'])
if containers:subprocess.run(['docker','stop','--time','20',*containers],check=True,stdout=subprocess.DEVNULL)
time.sleep(3)
alive=[]
for row in owned:
 p=Path('/proc')/str(row['pid'])
 try:
  if (p/'stat').read_text().split()[21]==row['start']:alive.append(row['pid'])
 except OSError:pass
receipt=dict(time=time.time(),owned_processes=owned,stopped_containers=containers,remaining_original_pids=alive)
for r in roots:(r/'USER-STOP-RECEIPT.json').write_text(json.dumps(receipt,indent=2))
print(json.dumps(dict(stopped_containers=len(containers),remaining_original_pids=alive)))
