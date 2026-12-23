import json,pathlib,collections,re,os
p=pathlib.Path('dr-five25-20261219/five')
d=json.loads((p/'checked.json').read_text())
def rows(file):
 return [json.loads(b) for b in file.read_bytes().splitlines(True) if b.endswith(b'\n') and b.strip()] if file.exists() else []
def load(f):return json.loads(f.read_bytes()) if f.exists() else {}
def jobs():
 for j in d['jobs']:
  a=p/'runs'/j['job']/'parent/audit'
  yield j['row']['task'][:50],j['label'],a

import ctypes as c
lib=c.CDLL('libzstd.so.1')
lib.ZSTD_decompress.restype=c.c_size_t
buf=c.create_string_buffer(64000000)
for t,l,a in jobs():
 if l not in ['delta','recuris']:continue
 f=next((a/'home').rglob('*.zstd'))
 dat=f.read_bytes();n=lib.ZSTD_decompress(buf,len(buf),dat,len(dat))
 assert n<len(buf)
 events=[json.loads(z) for z in buf.raw[:n].splitlines() if z]
 history={x['callId'] for x in rows(a/'dsh.jsonl') if x.get('tool')=='read'}

 from collections import Counter
 c1=Counter();prev={};cache={};seen=set()
 for i,x in enumerate(events):
  if x['type']!='tool/result':continue
  m=x['data']['message'];call=m['toolCallId']
  if call not in history:continue
  s=m['content'][0].get('text','') if type(m['content'])==list else str(m['content'])
  kind=x['surfaceOp']['op'] if type(x.get('surfaceOp'))==dict else str(x.get('surfaceOp'))
  c1[kind]+=1
  if kind=='append':
   if s.startswith('<path>'):
    c1['ok']+=1
   if s in prev and s.startswith('<path>'):
    c1['repeat']+=1
    prior=prev[s]
    if prior in cache:
     c1['after_replace']+=1
     c1['after_archive']+=int(events[cache[prior]]['data']['message']['content'][0]['text'].startswith('Archived receipt'))
     c1['immediate']+=int(sum(z['type']=='assistant/message' for z in events[cache[prior]:i])==1)
   prev[s]=call
   c1['cursors']+=int('next_offset' in s)
  if kind=='replace':
   cache[call]=i
   c1['archive']+=int(s.startswith('Archived receipt'))
   c1['one']+=int(sum(z['type']=='assistant/message' for z in events[max(0,next(j for j in range(i-1,-1,-1) if events[j]['type']=='tool/result' and events[j]['data']['message']['toolCallId']==call)):i])==1)
 print(json.dumps([a.parent.parent.name,t,l,len(history),c1]))
