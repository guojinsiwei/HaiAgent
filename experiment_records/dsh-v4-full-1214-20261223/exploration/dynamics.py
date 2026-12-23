from summary import *
from review import acts,r,p
from collections import defaultdict
calls=defaultdict(list)
for line in gzip.open('audit_calls.jsonl.gz'):
 x=json.loads(line);calls[x[0]].append(x)
assert set(calls)==set(acts)
routes=labels('routes_*.tsv',4)
for a in A:
 ids=[i for i in acts if r[i]['a']==a]
 eligible=Counter();stats=Counter()
 for i in ids:
  s=acts[i];ss=calls[i]
  solve={x[1]+1:x for x in ss if x[2]=='solver'}
  assert len(solve)==r[i]['turns']
  stop=s[-1][0]; comps=[x[1] for x in ss if x[2]=='compaction' and x[1]<stop]
  stats['solver']+=stop
  stats['compressed']+=int(bool(comps))
  stats['compactions']+=len(comps)
  seen=set();repeat=[]; same_solver=0
  for j,(step,c,o) in enumerate(s,1):
   if o.strip() in ('','(no output)'):continue
   if (c,o) in seen:
    prev=[u for u,d,t in s[:j-1] if (c,o)==(d,t)]
    if any(solve[u][10]==solve[step][10]for u in prev):same_solver+=1
    repeat.append((j,step))
   seen.add((c,o))
  if repeat:
   stats['with_dup']+=1
   stats['first_before_comp']+=int(not comps or repeat[0][1]<=comps[0])
   stats['n_dup']+=len(repeat)
   stats['dup_same_body']+=same_solver
  if len(s)>=100:
   stats['full']+=1
   for j,step in repeat:stats['dup_'+str((j-1)//20)]+=1
  if i in routes:
   seq=sorted(v for v in routes[i][:3] if v)
   eligible[seq[1]if len(seq)>1 else 101]+=1
  for q in ss:
   if q[2]=='solver' and q[1]<stop:
    stats['in']+=q[14];stats['cached']+=q[16];stats['out']+=q[15]
 print(a,stats,'second',sorted(eligible.elements()))
 print('matched same 32 solver rounds')
 group=cohorts(p)['new']
 ws=[(g[a],min(32,min(v['turns']for v in g.values()))) for g in group.values()]
 print('solvers',sum(t for _,t in ws),'comp',sum(x[2]=='compaction' and x[1]<t for v,t in ws for x in calls[v['blind']]),'aux',Counter(x[2] for v,t in ws for x in calls[v['blind']] if x[2]!='solver'and x[1]<t))
 print('timecourse',[(j,sum(1 for i in ids if len(acts[i])>=100 and any((c,o)in [e[1:]for e in acts[i][:k]]and o.strip()not in ('','(no output)')for k,(_,c,o)in enumerate(acts[i][:j])) ))for j in (10,20,40,60,80,100)])
