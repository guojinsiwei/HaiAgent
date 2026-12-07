from pathlib import Path
import base64
import json
import subprocess

remote = r'''
from pathlib import Path
import hashlib,json,os,socket,subprocess,sys,time
root=Path('/mnt/data3/surf3/thld-v2-v011-loop6-cap400-20261201');ready=json.loads((root/'ready.json').read_text())
assert socket.gethostname()=='l20-G8600-V7'
for name,digest in ready['deployment_sha256'].items():assert hashlib.sha256((root/name).read_bytes()).hexdigest()==digest,name
assert ready['method']=='THLD_v2-0.1.1' and ready['total_tasks']==6 and ready['concurrency']==5 and ready['max_requests']==400
verify=json.loads((root/'ENTRY-VERIFY.json').read_text());assert verify['model_calls']==0 and verify['linux_tests']==31
assert ready['prior_attempts_replayed'] is False and not (root/'USER-STOP').exists() and not list((root/'state').glob('*.started'))
data=sys.stdin.buffer.read();assert json.loads(data)['key']
with (root/'launch.json').open('x') as receipt,(root/'campaign.log').open('x') as log:
    process=subprocess.Popen([str(root/'venv/bin/python'),str(root/'coordinator.py')],cwd=root,stdin=subprocess.PIPE,stdout=log,stderr=log,start_new_session=True)
    process.stdin.write(data);process.stdin.close()
    record={'pid':process.pid,'start_ticks':(Path('/proc')/str(process.pid)/'stat').read_text().split()[21],'time':time.time(),'tasks':6,'concurrency':5,'maxRequests':400}
    json.dump(record,receipt);receipt.flush();os.fsync(receipt.fileno());print(json.dumps(record))
'''
command = "python3 -c \"import base64;exec(base64.b64decode('" + base64.b64encode(remote.encode()).decode() + "'))\""
payload = {'key': Path('.runtime-secrets/taotoken-evolution-20261123.key').read_text().strip()}
result = subprocess.run(['ssh', '-T', '-o', 'BatchMode=yes', 'surf3-new', command], input=json.dumps(payload), capture_output=True, text=True, timeout=60)
print(result.stdout);print(result.stderr.replace(payload['key'], '[redacted]')[-1500:]);raise SystemExit(result.returncode)
