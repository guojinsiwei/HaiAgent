from pathlib import Path
import re, gzip, json, sys, csv, statistics as st, collections as co
A=['delta_v4','high','rb']
D,H,R=A
pd=co.defaultdict(dict)
docs=[];tasks={}
for l in gzip.open(Path(__file__).with_name('gym.jsonl.gz')):
 z=json.loads(l)
 if 'pre' in z:tasks[z['task']]=z;continue
 key=z['task'],z['n']
 assert z['arm'] not in pd[key]
 pd[key][z['arm']]=z
 docs.append(z)
full={k:g for k,g in pd.items()if len(g)==3}
for k,g in full.items():assert len({z['obs']for z in g.values()})==1
def matches(task,n=None,arm=None):
 return [z for z in docs if z['task'].endswith(str(task)) and (n==None or n==z['n']) and (arm==None or arm==z['arm'])]
def get(task,n,a=D):return matches(task,n,a)[0]
def name(t):return t.split('__')[-1]
def short(s,n=100):
 s=' '.join(str(s).split());return s if len(s)<=n else s[:n//2]+' … '+s[-n//2:]
def scores(g):return ''.join(str(int(g[a]['score']))if a in g else '?'for a in A)
def cases(a=D,cond=lambda k,g:True):return [g[a]for k,g in full.items()if cond(k,g)]
def key(z):return name(z['task']),z['n'],z['arm']
def ts(z):return [(x[0],x[1],x[2],x[3],x[4])for x in z['actions']]
def save(path,r):
 with open(path,'w',newline='',encoding='utf-8-sig') as f:
  c=csv.DictWriter(f,fieldnames=list(r[0]));c.writeheader();c.writerows(r)
if __name__=='__main__':
 print(len(docs),len(full),len(tasks))
 for k,g in sorted(full.items()):
  if scores(g) not in ('000','111'):
   print(name(k[0]),k[1], scores(g),' '.join(str(g[a]['sol']['turns'])for a in A),','.join(str(z)for z in g[D]['files'])[:125])
