"""Bind anonymized input IDs to the first possible later solver decision."""
from pathlib import Path
import json,sys,hashlib
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R.parent))
from score import timing
from validate import load,digest
def build():
 t=timing('tb2')
 follow={}
 for k,item in load('tb2/mapping.json').items():
  q=item['task']
  z=t[q,item['method']]
  assert len(z)==item['n']
  assert all(0<x<y<10**9 for x,y in z)
  follow[k]={str(i+1):next((j+1 for j,(x,_) in enumerate(z) if x>end),0) for i,(_,end) in enumerate(z)}
 (R/'follow.json').write_text(json.dumps(follow,indent=1),encoding='utf8')
def lock():
 assert set(load('tb2/tasks.json'))==set(load('refined/probes.json'))
 hashes={f:digest(R/f) for f in ['probes.json','rules.md','follow.json','../annotation-lock.json']}
 if not (R/'design.json').exists():(R/'design.json').write_text(json.dumps(hashes,indent=2),encoding='utf8')
 assert hashes==load('refined/design.json')
if __name__=='__main__':
 build()
 if (R/'probes.json').is_file():lock()
