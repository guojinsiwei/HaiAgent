"""Test a Docker bulk image cleanup restricted to one approved trial UUID."""
import base64
import collections
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
manifest = json.loads((ROOT/'A-owned-snapshot-candidates.json').read_text(encoding='utf-8'))
groups = collections.defaultdict(list)
for r in manifest['images']:
    groups[r['owner']].append(r)
owner = max(groups, key=lambda x: len(groups[x]))
payload = dict(owner=owner, records=groups[owner])
source = '''import base64,http.client,json,socket,time,urllib.parse,os
class D(http.client.HTTPConnection):
 def connect(self):
  self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);self.sock.settimeout(1800);self.sock.connect('/var/run/docker.sock')
def req(method,path):
 c=D('localhost');t=time.monotonic();c.request(method,path);r=c.getresponse();body=r.read();c.close();return r.status,json.loads(body),round(time.monotonic()-t,3)
def emit(**d): print(json.dumps(d),flush=True)
p=json.loads(base64.b64decode('__DATA__'));owner=p['owner'];approved={r['id']:r for r in p['records']}
emit(kind='owner_prune_preflight',owner=owner,approved=len(approved),pid=os.getpid())
f=urllib.parse.quote(json.dumps({'label':['org.bestfgs.lhtb.trial='+owner]}))
code,current,t=req('GET','/images/json?all=1&filters='+f);assert code==200
assert current and all(r['Id'] in approved and set(r['RepoTags'])==set(approved[r['Id']]['tags']) for r in current)
assert all((r['Labels'] or {}).get('org.bestfgs.lhtb.trial')==owner for r in current)
emit(kind='owner_prune_started',owner=owner,current=len(current),inventory_seconds=t)
f=urllib.parse.quote(json.dumps({'label':['org.bestfgs.lhtb.trial='+owner],'until':['2026-10-04T00:00:00+08:00'],'dangling':['false']}))
code,out,t=req('POST','/images/prune?filters='+f)
emit(kind='owner_prune_complete',owner=owner,status=code,seconds=t,result=out)
'''.replace('__DATA__',base64.b64encode(json.dumps(payload).encode()).decode())
p = subprocess.Popen(['ssh','-o','BatchMode=yes','-o','ServerAliveInterval=20','-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236','python3','-'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
p.stdin.write(source.encode());p.stdin.close()
with (ROOT/'owner-prune-test.jsonl').open('w',encoding='utf-8') as log:
    for line in p.stdout:
        text=line.decode(errors='replace');log.write(text);log.flush();d=json.loads(text)
        if 'result' in d:
            d['deleted_entries']=len(d['result'].get('ImagesDeleted') or []);d['space_reclaimed']=d['result'].get('SpaceReclaimed');del d['result']
        print(json.dumps(d),flush=True)
print(p.stderr.read().decode(errors='replace'),flush=True)
raise SystemExit(p.wait())
