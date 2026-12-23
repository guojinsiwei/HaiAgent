"""Build the separately masked overlap sample without changing the first cohort."""
from blind import H, mask, windows
from validate import load
from score import rows
import hashlib, json, re, shutil
R=H/'legacy'
tasks=sorted(load('tb2/tasks.json'))
def filtered(row):
 return [s for s in row['steps'] if not re.match('^Error: (invalid justification|sandbox escalation)',s.get('out') or '',re.I)]
if __name__=='__main__':
 (R/'blind').mkdir(exist_ok=True)
 (R/'tb2').mkdir(exist_ok=True)
 for f in ('tasks.json','rubric.json'):
  shutil.copyfile(H/'tb2'/f,R/'tb2'/f)
 shutil.copyfile(H/'view.py',R/'view.py')
 index={}
 for row in rows('legacy/traces.jsonl'):
  task=row['task']
  code='T%02d-'%tasks.index(task)+hashlib.sha256(('legacy2010:'+task).encode()).hexdigest()[:6]
  steps=[[i,mask(s['cmd']),mask(s['out']),s.get('exit')] for i,s in enumerate(filtered(row),1)]
  assert code not in index
  index[code]=[task,len(steps)]
  (R/'blind'/(code+'.json')).write_text(json.dumps(dict(id=code,task=task,steps=steps,windows=windows(len(steps))),ensure_ascii=False),encoding='utf8')
 print('Overlap:',len(index),'max',max(n for t,n in index.values()))
 print(' '.join(k[:3]+'='+str(n) for k,(t,n) in sorted(index.items())))
 (R/'index.json').write_text(json.dumps(index,sort_keys=True,indent=2),encoding='utf8')
