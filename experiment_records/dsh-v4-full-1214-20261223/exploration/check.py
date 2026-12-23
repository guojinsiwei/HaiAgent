from slices import *
import statistics as st
A=('delta_v4','high','rb')
def normalize(c,o):
 # Ignore only the injected per-request pipeline marker and blanks at the end.
 o=re.sub(r'(?m)(?:\[stderr\]\s*)?KZ_PIPESTATUS_V1:[0-9a-f]{32}:[^\r\n]*','',o)
 return c.strip(),o.strip()
def metrics(seq):
 count=Counter()
 exact=Counter()
 for step,c,o in seq:
  k=normalize(c,o)
  if not k[1] or k[1] in ('(no output)','(no output, exit code 0)'):continue
  count[k]+=1
  exact[c,o]+=1
 return [sum(max(0,v-1) for v in exact.values())/len(seq),sum(max(0,v-1) for v in count.values())/len(seq),sum(max(0,v-2)for v in count.values())/len(seq),max(count.values(),default=0),len(count)]
def cohorts(pairs):
 return {b:{(t,n):g for (batch,t,n),g in pairs.items()if batch==b} for b in ['new','old']}
def window(g,w,mode='action'):
 # Equal opportunity even if one side submitted early.
 if mode=='action':
  m=min(w,*(len(r['actions'])for r in g.values()))
  return {a:r['actions'][:m]for a,r in g.items()}
 m=min(w,*(r['turns'] for r in g.values()))
 return {a:[x for x in r['actions']if x[0]<=m]for a,r in g.items()}
def meanrows(lst):
 return [round(st.mean(col),4) for col in zip(*lst)]
def agg(d):
 tasks=sorted({t for t,n in d})
 def avg(t,a):return meanrows([v[a] for (k,n),v in d.items()if k==t])
 for t in tasks:print(' ',t,*[avg(t,a)for a in A])
 print(' micro',*[meanrows([v[a]for v in d.values()])for a in A])
 print(' macro',*[meanrows([avg(t,a) for t in tasks])for a in A])
def candidate(c):
 return bool(re.search(r'^(?:edit|write) \{|\.write(?:_text|_bytes)?\(|\bsed\s+-\w*i|>+\s*[\w/.]+\.py\b|git (?:checkout|restore|apply|reset)\b|\bpatch\s+-|open\(.{0,110}, *[\'"](?:w|a)',c,re.S))
if __name__=='__main__':
 pairs,pre,rows=read()
 for b,d in cohorts(pairs).items():
  for w,m in [(12,'action'),(32,'action'),(32,'step')]+([(100,'action'),(100,'step')]if b=='new' else []):
   cut={k:window(g,w,m)for k,g in d.items()}
   print(b,m,w,len(d),[sum(len(g[a])for g in cut.values())for a in A])
   agg({k:{a:metrics(v) for a,v in g.items()} for k,g in cut.items()})
  if b=='old':continue
  print('CANDIDATES')
  for (k,n),g in d.items():
   for a,s in window(g,100).items():
    i=g[a]['blind']
    edits=[(j,clip(' '.join(c.split()),68))for j,(_,c,o)in enumerate(s,1) if candidate(c)]
    if edits:print(k,i,len(edits),edits[:3])
