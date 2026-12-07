from pathlib import Path
import json,collections
r=Path('/data/share/lizh639/zh-b-fullgraph-reset-20261112/B/osworld_verified/arms/without_memory')
paths=list(r.glob('update-*/model/wire-audit.jsonl'))+list(r.glob('learning-recovery/*/*/model/wire-audit.jsonl'))
def size(v):return len(json.dumps(v,ensure_ascii=False,separators=(',',':')))
for p in paths:
 for line in p.read_text().splitlines():
  x=json.loads(line);row={'path':str(p.relative_to(r)),'request':x['request'],'text_bytes':x.get('text_bytes'),'fields':[],'trajectories':[]}
  for m in x.get('messages',[]):
   for c in m.get('content',[]):
    if c.get('type')!='text':continue
    try:v=json.loads(c['text'])
    except:continue
    if not isinstance(v,dict):continue
    row['fields'].append({k:size(z) for k,z in v.items()})
    for tid,t in v.get('training_trajectories',{}).items():
     state=t.get('native_state',{});counts=collections.Counter();strings=collections.Counter()
     def walk(v):
      if isinstance(v,str) and len(v)>=80:strings[v]+=1
      elif isinstance(v,dict):
       for a in v.values():walk(a)
      elif isinstance(v,list):
       for a in v:walk(a)
     walk(t)
     row['trajectories'].append({'task':tid,'fields':{k:size(z) for k,z in t.items()},'state_fields':{k:size(z) for k,z in state.items()},'duplicate_long_string_chars':sum(len(s)*(n-1) for s,n in strings.items() if n>1)})
  print(json.dumps(row),flush=True)
