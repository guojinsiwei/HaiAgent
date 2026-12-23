"""Read request metadata from the same matched paths as the action audit."""
from check import *
import subprocess
pairs,_,_=read()
paths={r['blind']:r['path'] for g in cohorts(pairs)['new'].values() for r in g.values()}
src='paths='+repr(paths)+'\n'+"""
from pathlib import Path
import json,hashlib,gzip,sys
plan=json.load(open('design.json'))
with gzip.GzipFile(fileobj=sys.stdout.buffer,mode='wb') as f:
 for ident,path in paths.items():
  d=Path(path)
  assert Path('runs').resolve() in d.resolve().parents and (d/'official.json').exists()
  assert json.load(open(d/'solved.json'))['plan']==plan['id']
  for line in open(d/'physical.jsonl'):
   e=json.loads(line)
   if e['event']!='ok':continue
   assert e['plan']==plan['id'] and e['returned']==e['requested']==plan['cfg']['model']
   u=e['usage'];mark=lambda k:hashlib.sha256(e[k].encode()).hexdigest()[:24] if e.get(k) else None
   f.write(json.dumps([ident,e['step'],e['role'],e['temperature'],e.get('echo'),e.get('thinking'),e['returned'],e.get('fingerprint'),e.get('snapshot'),e['route']['peer'],e['body_sha'][:24],mark('completion_id'),mark('request_id'),e['toolnames'],u['prompt_tokens'],u['completion_tokens'],(u.get('prompt_tokens_details') or {}).get('cached_tokens'),e.get('endpoint')]).encode()+b'\\n')
"""
r=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','StrictHostKeyChecking=yes','surf3-new','cd /mnt/data3/surf3/motivation-classics-20261220/dsh-v4-full-1214-20261223 && python3 -B -'],input=src.encode(),capture_output=True)
if r.returncode:raise RuntimeError(r.stderr.decode()[-500:])
print(len(gzip.decompress(r.stdout).splitlines()))
Path('audit_calls.jsonl.gz').write_bytes(r.stdout)
