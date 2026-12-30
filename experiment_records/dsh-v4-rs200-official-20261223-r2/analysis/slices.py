from pathlib import Path
from collections import Counter,defaultdict
import json,hashlib,gzip,re
def unpack(e):
 step,t,i,status,out=e
 if not isinstance(i,dict) or t in ('skill','exit_plan_mode') or t.startswith('kz_') or '"executed":false' in out[:140] or status=='error' and t in ('edit','write'):return None
 cmd=i.get('command') if t=='bash' else t+' '+json.dumps(i,ensure_ascii=False)
 return (step,cmd,out) if cmd else None
def read():
 rows={};pre={};groups=defaultdict(dict)
 for line in gzip.open('events.jsonl.gz'):
  r=json.loads(line);k=r['task']
  if 'pre' in r:pre[k]=r['pre'];continue
  r['actions']=[z for z in map(unpack,r['ev']) if z]
  r['blind']=hashlib.sha256(('r2-2d5271c245ab|'+r['path']).encode()).hexdigest()[:6]
  groups[r['batch'],k,r['n']][r['a']]=r
  rows[r['blind']]=r
 pairs={k:g for k,g in groups.items() if 'delta_v4' in g and 'rb' in g}
 assert all(len(set(r['obs'] for r in g.values()))==1 for g in pairs.values())
 return pairs,pre,rows
def clip(x,n):
 return x if len(x)<=n else x[:n//2]+' ... '+x[-n//2:]
def report(k,rows):
 out=Path('blind')/k;out.mkdir(exist_ok=True,parents=True)
 for rid,actions in rows.items():
  (out/(rid+'.txt')).write_text('\n'.join(f'#{i} | {cmd}\n=> {res}\n' for i,(_,cmd,res) in enumerate(actions,1)),encoding='utf-8')
  (out/(rid+'.short')).write_text('\n'.join(f'#{i} '+clip(' '.join(cmd.split()),150)+' => '+clip(' '.join(res.split()),140) for i,(_,cmd,res) in enumerate(actions,1)),encoding='utf-8')
if __name__=='__main__':
 pairs,pre,rows=read()
 for k in pre:
  r={r['blind']:r['actions'][:12] for r in rows.values() if r['task']==k}
  print(k,len(r))
  report(k,{'seed':pre[k],**r})
