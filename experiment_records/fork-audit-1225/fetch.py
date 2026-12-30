from pathlib import Path as P
import json,re,hashlib,base64,gzip
D=P('/EXAMPLE_WORKSPACE/motivation-classics-20261220/tb-app-fork-20261225')
def rd(p):return json.loads(p.read_bytes()) if p.is_file() else {}
plan=rd(D/'design.json')
assert plan['id']=='e5e4652b9497d4797b81881a458a586487557d0e2b5c7fb41eaf0cf0d599764e'
out=[]
for p in plan['points']:
 for f in sorted((D/'runs'/p['id']).glob('*/*/attempt-*/job.json')):
  d=f.parent;j=rd(f);g=rd(d/'official.json');a=[];calls={}
  assert j['experiment']==plan['id']
  if g:assert g['score']==rd(d/'audit/official.json')['score']
  for l in (d/'audit/dsh.jsonl').open():
   e=json.loads(l)
   if e['type']=='tool_call' and e.get('callId'):calls[e['callId']]=e
   if e['type']!='tool_result':continue
   if e.get('callId') not in calls:
    print('unmatched',p['task'],list(e),e.get('status'),file=__import__('sys').stderr);continue
   c=calls.pop(e['callId']);t=c['tool'];i=c['input'];r=str(e.get('result',''))
   if t.startswith('kz_') or '"executed":false' in r:continue
   cmd=str(i.get('command',i.get('file_path','')))
   err=re.findall(r'\[exit code: (\d+)\]',r)
   exc=re.findall(r'\b([A-Za-z]+Error|[A-Za-z]*Exception):',r)
   audit=re.findall(r'APPWORLD_AUDIT ([^\n]+)',r)
   u={}
   if audit:
    try:u=json.loads(audit[-1])
    except:pass
   def digest(v):return hashlib.sha256(v.encode()).hexdigest()[:20]
   if p['benchmark']=='appworld':
    body=' '.join(re.findall(r'\b(?:apis?\.)?\w+\.\w+(?=\()|--read-only|client\.py|api_docs|complete_task|assert\b|ground_truth|/tests/',cmd))
    desc=''
   else:
    body=cmd[:10000]
    desc=str(i.get('description',''))[:120]
   a.append([t,body,desc,int(err[-1]) if err else int(e['status']=='error'),exc[-1] if exc else '',u.get('revision'),u.get('submitted'),digest(str(i.get('command',i))),digest(r),len(r),bool(re.search(r'(?i)\b(?:passed|matches|success|ok|correct|all good)\b',r)),bool(re.search(r'(?i)assertionerror|traceback \(most recent|syntaxerror|command not found',r))])
  out.append([p['benchmark'],p['task'],j['repeat'],j['arm'],j['attempt'],g.get('score'),a,rd(d/'meter.json').get('tokens'),rd(d/'audit/device/identity.json').get('observations')])
print(base64.b64encode(gzip.compress(json.dumps(out).encode())).decode())
