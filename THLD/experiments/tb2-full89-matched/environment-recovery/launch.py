from pathlib import Path
import base64,json,subprocess,sys
R='/mnt/sdb/home/lizh639/thld-tb2-full89-matched-20261126/environment-recovery-20261126'
code='''from pathlib import Path
import hashlib,json,os,signal,subprocess,sys,time
r=Path(%r);old=r.parent
proof=json.loads((r/'VERIFIED.json').read_text())
for name,digest in proof['deployment_sha256'].items():assert hashlib.sha256((r/name).read_bytes()).hexdigest()==digest,name
assert not (r/'launch.json').exists()
launch=json.loads((old/'launch.json').read_text());pid=launch['pid'];p=Path('/proc')/str(pid)
expected=json.loads((old/'START-VERIFY.json').read_text())
assert (p/'stat').read_text().split()[21]==expected['start_ticks']
assert str(old/'coordinator.py').encode() in (p/'cmdline').read_bytes().split(b'\\0')
payload=sys.stdin.buffer.read()
# Signal only the dispatcher PID. Its paid child workers remain alive and are adopted.
fd=os.pidfd_open(pid)
assert (p/'stat').read_text().split()[21]==expected['start_ticks']
signal.pidfd_send_signal(fd,signal.SIGTERM);os.close(fd)
for _ in range(100):
 if not p.exists() or not (p/'cmdline').read_bytes():break
 time.sleep(.1)
else:raise RuntimeError('Original dispatcher did not exit')
with (r/'launch.json').open('x') as receipt,(r/'campaign.log').open('x') as log:
 args=['/mnt/sdb/home/lizh639/tb2-hld-v9-failed8-20261022/venv/bin/python',str(r/'resume.py')]
 child=subprocess.Popen(args,cwd=r,stdin=subprocess.PIPE,stdout=log,stderr=log,start_new_session=True)
 child.stdin.write(payload);child.stdin.close()
 record=dict(pid=child.pid,start_ticks=(Path('/proc')/str(child.pid)/'stat').read_text().split()[21],replaced_dispatcher=pid,time=time.time())
 json.dump(record,receipt)
 (old/'CONTINUATION.json').write_text(json.dumps(dict(root=str(r),**record),indent=2))
 print(json.dumps(record))
'''%R
encoded=base64.b64encode(code.encode()).decode()
command='python3 -c '+"\"import base64;exec(base64.b64decode('"+encoded+"'))\""
payload=dict(key=Path('.runtime-secrets/taotoken-evolution-20261123.key').read_text().strip())
result=subprocess.run(['ssh','-o','ConnectTimeout=15','-o','IPQoS=none','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3','-i','C:/Users/54177/.ssh/cubestudio_notebook','-o','BatchMode=yes','lizh639@172.16.108.236',command],input=json.dumps(payload),text=True,capture_output=True,timeout=90)
print(result.stdout);print(result.stderr);sys.exit(result.returncode)
