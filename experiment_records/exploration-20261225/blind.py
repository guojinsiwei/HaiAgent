import json,gzip,collections as co,csv,re,sys
from pathlib import Path as P
def load():
 r={};seeds={};time=[]
 for f in ['receipts.jsonl.gz','gym.jsonl.gz']:
  if not P(f).exists():continue
  for line in gzip.open(f):
   z=json.loads(line)
   if 'at' in z:time.append(z['at']);continue
   if f=='receipts.jsonl.gz' and z.get('group')=='gym' and P('gym.jsonl.gz').exists():continue
   if 'pre' in z:seeds[z['task']]=z;continue
   r[z['blind']]=z
 return r,seeds,time
def triples(r):
 g=co.defaultdict(dict)
 for z in r.values():
  g[z['task'],z['n']][z['arm']]=z
 full={k:x for k,x in g.items() if len(x)==3}
 for k,x in full.items():
  assert len({z['obs'] for z in x.values()})==1,k
 return full
def clip(s,n):
 s=' '.join(s.split())
 return s if len(s)<=n else s[:n//2]+' ~ '+s[-n//2:]
def line(i,v):
 tool,cmd,_,o,h=v
 if tool!='bash':return ''
 c=cmd.get('command','')
 if re.search(r'\b(?:python[\d.]*|py\.test|pytest|tox|sympy\.test|pytest_main|bash|sh|make|pylint|mypy)\b|\.py(?:\s|$)',c) and not re.match(r'^\s*(?:cat |sed -n|rg |grep |head |tail |git diff |ls |nl |find |wc -l )[^|;&]*$',c.strip()):
  return f' {i} {clip(c,170)} => {clip(o,200)}'
 return ''
if __name__=='__main__':
 r,seeds,t=load();g=triples(r)
 print(t,len(r),len(g),co.Counter(k[0] for k in g))
 print('n',co.Counter(x['group'] for x in r.values()))
 for task,s in seeds.items():
  if s['group']=='gym':continue
  suffix=task.split('-')[-1];d=P('blind')/suffix;d.mkdir(parents=True,exist_ok=True)
  a={z['blind']:z['actions'][:12] for x in g.values() for z in x.values() if z['task']==task}
  pfx=[['bash',cmd,None,out,''] for tool,cmd,out in s['pre']]
  lines=[]
  for bid,v in [('seed',pfx),*sorted(a.items())]:
   lines.append(bid+' '+' '.join(ss for i,z in enumerate(v,1) if (ss:=line(i,z))))
   (d/(bid+'.txt')).write_text('\n'.join(f"{i} {z[0]} {json.dumps(z[1],ensure_ascii=False)}\n=>{z[3]}" for i,z in enumerate(v,1)),encoding='utf-8')
  (d/'probes.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8')
