from check import *
p,pre,r=read()
acts={x[a]['blind']:seq for x in cohorts(p)['new'].values() for a,seq in window(x,100).items()}
def show(ids,lo=1,hi=100,n=110,m=84):
 for id in ids.split():
  print(id, len(acts[id]))
  for i,(_,c,o) in enumerate(acts[id],1):
   if lo<=i<=hi:print(i,clip(' '.join(c.split()).replace('cd /testbed && ',''),n),'=>',clip(' '.join(o.split()),m))
if __name__=='__main__':
 import sys
 if sys.argv[1:]:show(sys.argv[1],*map(int,sys.argv[2:]));sys.exit()
 for id,seq in sorted(acts.items()):
  out=[]
  for i,(_,c,o) in enumerate(seq,1):
   if not candidate(c) or ('git checkout' in c and 'write(' not in c):continue
   if re.search(r'(xarray/core|src/_pytest|pylint/lint|testing/|tests/|xarray/tests)',c) or re.search(r'^\w{1,6} = .+\.py',c,re.M):
    out.append((i,clip(' '.join(c.split()).replace('cd /testbed && ',''),94),clip(' '.join(o.split()),50)))
  if out:print(id,len(seq),len(out),*out[:3])
