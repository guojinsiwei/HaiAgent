"""Measure exact approved-tag deletion after fresh ID/ownership verification."""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
records = json.loads((ROOT/'A-owned-snapshot-candidates.json').read_text(encoding='utf-8'))['images'][-2:]
source = '''import http.client,json,socket,time,urllib.parse
class D(http.client.HTTPConnection):
 def connect(self):
  self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);self.sock.settimeout(120);self.sock.connect('/var/run/docker.sock')
def req(method,path):
 c=D('localhost');t=time.monotonic();c.request(method,path);r=c.getresponse();body=r.read();c.close();return r.status,json.loads(body),round(time.monotonic()-t,3)
records=__RECORDS__
for r in records:
 tag=r['tags'][0];path='/images/'+urllib.parse.quote(tag,safe='')
 code,d,t=req('GET',path+'/json')
 if code!=200: print(json.dumps(dict(id=r['id'],inspect_status=code,inspect_seconds=t)),flush=True);continue
 assert d['Id']==r['id'];assert d['Config']['Labels']['org.bestfgs.lhtb.trial']==r['owner'];assert set(d['RepoTags'])==set(r['tags'])
 code,out,td=req('DELETE',path+'?force=false&noprune=true')
 print(json.dumps(dict(id=r['id'],tag=tag,inspect_seconds=t,delete_seconds=td,status=code,response=out)),flush=True)
'''.replace('__RECORDS__', repr(records))
p = subprocess.run(['ssh','-o','BatchMode=yes','-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236','python3','-'],input=source.encode(),capture_output=True)
(ROOT/'tag-delete-test.jsonl').write_bytes(p.stdout)
print(p.stdout.decode(errors='replace'))
if p.stderr: print(p.stderr.decode(errors='replace'))
raise SystemExit(p.returncode)
