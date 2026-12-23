from inspect_blind import *
for arg in sys.argv[1:]:
 i,k,*ls=map(int,arg.split(':'))
 v=records[order[i]];print(i)
 for n in ls:
  a=v["steps"][n-1]
  print(n,shorten(a['cmd'],k) if k>0 else shorten(a['out'],-k))
