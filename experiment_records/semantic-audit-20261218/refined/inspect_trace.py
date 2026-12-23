"""Offline display helper. No method, grade or content from model prompts."""
from pathlib import Path
import json, sys
R=Path(__file__).resolve().parent
def show(t,k=55,ns='all'):
 for p in sorted((R.parent/'blind').glob(t+'*.json')):
  a=json.loads(p.read_bytes());print(p.stem,a['task'])
  if (R/'probes.json').exists():print(json.loads((R/'probes.json').read_bytes())[a['task']])
  df=json.loads((R/'follow.json').read_bytes())[p.stem]
  def head(x):return x if len(x)<=k else x[:k//2]+'…'+x[-k//2:]
  for i,c,o,e in a['steps']:
   if ns!='all' and not any(int(s.split('-')[0])<=i<=int(s.split('-')[-1]) for s in ns.split(',')): continue
   print(str(i)+'→'+str(df[str(i)]),head(c),e,head(o))
if __name__=='__main__':
 sys.stdout.reconfigure(encoding='utf8')
 for t in sys.argv[1].split(','):show(t,int(sys.argv[2]) if len(sys.argv)>2 else 55,sys.argv[3] if len(sys.argv)>3 else 'all')
