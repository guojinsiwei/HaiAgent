from pathlib import Path
import collections,csv,statistics
def read(path):
 with open(path,encoding='utf-8-sig')as f:return list(csv.DictReader(f))
def save(path,rows):
 with open(path,'w',encoding='utf-8-sig',newline='')as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]))
  w.writeheader()
  w.writerows(rows)
V,G='SWE-Verified','SWE-Gym'
A=['delta_v4','high','rb']
expected={(V,x['task'],x['n'],a):int(x[a]) for x in read('../swe-verified-r2-extra5-20261224/paired-100.csv')for a in A if x[a]!=''}
expected.update({(G,x['task'],x['repeat'],x['arm']):int(x['official']) for x in read('grade_check.csv')})
raw=read('combined_raw.csv')
print(len(raw),len(expected),collections.Counter(x['model_versions']for x in raw))
idx={}
for x in raw:
 key=x['bench'],x['task'],x['repeat'],x['arm']
 assert key not in idx,key
 assert int(x['score'])==expected[key],key
 idx[key]=x
assert set(idx)==set(expected),set(expected)-set(idx)
assert not sum(int(x['unknown'])for x in raw)
for x in raw:
 k=x['bench'],x['task'],x['repeat']
 x['matched']=int(all((*k,a)in idx for a in A))
 x['three_pass']=int(x['matched']and all(int(idx[*k,a]['score'])for a in A))
total=[];pair=[]
for scope in (V,G,'Combined'):
 for a in A:
  allrows=[x for x in raw if (x['bench']==scope or scope=='Combined')and x['arm']==a]
  s=[x for x in allrows if x['matched']]
  t={x['task']for x in s}
  one=[x for x in s if x['three_pass']]
  wt=statistics.mean(statistics.mean(int(x['score'])for x in s if x['task']==t0)for t0 in t)
  score=sum(int(x['score'])for x in s)
  total.append(dict(scope=scope,method=a,matched=len(s),passed=score,rate=round(100*score/len(s),3),distinct_tasks=len(t),tasks_with_pass=len({x['task']for x in s if int(x['score'])}),equal_task_rate=round(wt*100,3),tokens=sum(int(x['tokens'])for x in s),all_three_passed=len(one),tokens_three_passed=sum(int(x['tokens'])for x in one),all_graded=len(allrows),all_passed=sum(int(x['score'])for x in allrows)))
  print(*total[-1].values())
for k in sorted(set((x['bench'],x['task'],x['repeat'])for x in raw if x['matched'])):
 rr=dict(benchmark=k[0],task=k[1],repeat=k[2])
 for a in A:
  r=idx[*k,a]
  rr[a+'_pass']=r['score'];rr[a+'_tokens']=r['tokens']
 pair.append(rr)
save('combined_summary.csv',total)
save('combined_190.csv',pair)
