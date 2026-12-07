"""Single fresh launch on surf3; credential remains stdin-only/in-memory."""
from pathlib import Path
import base64,json,subprocess,sys
code=r'''
from pathlib import Path
import hashlib,json,os,socket,subprocess,sys,time
r=Path('/mnt/data3/surf3/thld-tb2-full89-20261127')
assert socket.gethostname()=='l20-G8600-V7'
proof=json.loads((r/'MIGRATION-VERIFIED.json').read_text())
for name,digest in proof['deployment_sha256'].items():assert hashlib.sha256((r/name).read_bytes()).hexdigest()==digest,name
assert json.loads((r/'CACHE-TRANSFER.json').read_text())['completed']==89
native=json.loads((r/'NATIVE-PREFLIGHT.json').read_text())
assert native['verified'] is True and native['system_dependencies_verified'] is True
payload=sys.stdin.buffer.read();assert json.loads(payload)['key']
with (r/'launch.json').open('x') as receipt,(r/'campaign.log').open('x') as log:
    child=subprocess.Popen([str(r/'venv/bin/python'),str(r/'coordinator.py')],cwd=r,stdin=subprocess.PIPE,stdout=log,stderr=log,start_new_session=True)
    child.stdin.write(payload);child.stdin.close()
    record=dict(host=socket.gethostname(),pid=child.pid,start_ticks=(Path('/proc')/str(child.pid)/'stat').read_text().split()[21],time=time.time(),tasks=89,concurrency_by_batch=[2,4])
    json.dump(record,receipt);receipt.flush();os.fsync(receipt.fileno())
    print(json.dumps(record),flush=True)
'''
command='python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode(code.encode()).decode()+'\'))"'
payload=dict(key=Path('.runtime-secrets/taotoken-evolution-20261123.key').read_text().strip())
result=subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=15','surf3-new',command],input=json.dumps(payload),text=True,capture_output=True,timeout=90)
print(result.stdout);print(result.stderr);sys.exit(result.returncode)
