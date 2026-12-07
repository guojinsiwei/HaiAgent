from pathlib import Path
import base64,json,subprocess,sys
code=r'''
from pathlib import Path
import hashlib,json,os,signal,socket,subprocess,sys,time
r=Path('/mnt/data3/surf3/thld-tb2-full89-20261127')
assert socket.gethostname()=='l20-G8600-V7'
assert not (r/'launch-5.json').exists() and not (r/'USER-STOP').exists()
proof=json.loads((r/'MIGRATION-VERIFIED.json').read_text())
for name,digest in proof['deployment_sha256'].items():assert hashlib.sha256((r/name).read_bytes()).hexdigest()==digest,name
sys.path.insert(0,str(r));from resume_support import identity,workers,restore
old=json.loads((r/'launch.json').read_text());expected=dict(pid=old['pid'],start_ticks=old['start_ticks'])
assert identity(old['pid'],r/'coordinator.py')==expected
payload=sys.stdin.buffer.read();assert json.loads(payload)['key']
override=dict(time=time.time(),concurrency=5,user_instruction='5并发吧',historical_concurrency_by_batch=[2,4],other_experiment_parameters_unchanged=True,deployment_sha256={n:hashlib.sha256((r/n).read_bytes()).hexdigest() for n in ('coordinator_5.py','resume_support.py')})
with (r/'CONCURRENCY-5.json').open('x') as f:json.dump(override,f,indent=2)
before=workers(r)
fd=os.pidfd_open(old['pid']);assert identity(old['pid'],r/'coordinator.py')==expected
signal.pidfd_send_signal(fd,signal.SIGTERM);os.close(fd)
for _ in range(100):
 if identity(old['pid'],r/'coordinator.py') is None:break
 time.sleep(.1)
else:raise RuntimeError('Previous dispatcher has not exited')
# Only the dispatcher received a signal. Existing paid workers are adopted.
with (r/'launch-5.json').open('x') as receipt,(r/'campaign-5.log').open('x') as log:
 child=subprocess.Popen([str(r/'venv/bin/python'),str(r/'coordinator_5.py')],cwd=r,stdin=subprocess.PIPE,stdout=log,stderr=log,start_new_session=True)
 child.stdin.write(payload);child.stdin.close()
 record=dict(host=socket.gethostname(),pid=child.pid,start_ticks=(Path('/proc')/str(child.pid)/'stat').read_text().split()[21],time=time.time(),tasks=89,concurrency=5,replaced_dispatcher=expected,previous_workers=before)
 json.dump(record,receipt,indent=2);receipt.flush();os.fsync(receipt.fileno())
 print(json.dumps(record),flush=True)
'''
cmd='/mnt/data3/surf3/thld-tb2-full89-20261127/venv/bin/python -c "import base64;exec(base64.b64decode(\''+base64.b64encode(code.encode()).decode()+'\'))"'
payload=dict(key=Path('.runtime-secrets/taotoken-evolution-20261123.key').read_text().strip())
p=subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=15','surf3-new',cmd],input=json.dumps(payload),text=True,capture_output=True,timeout=90)
print(p.stdout);print(p.stderr);sys.exit(p.returncode)
