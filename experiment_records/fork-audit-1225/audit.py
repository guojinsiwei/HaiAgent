import json,gzip,base64,collections,re,statistics
rows=json.loads(gzip.decompress(base64.b64decode(open('features.b64').read())))
groups=collections.defaultdict(dict)
for b,t,n,m,i,s,a,tok,obs in rows:
 if s!=None:groups[t,n][m]=(s,a,tok,obs)
G={k:v for k,v in groups.items()if len(v)==3}
M=['delta_v4','rb','high']
import csv
o=json.load(open('scores.json'))
def stats(t,a):
 app='_' in t
 first=next((i for i,q in enumerate(a) if q[6]),len(a))
 post=a[first+1:];a=a[:first+1]
 change=check=False
 for q in a:
  tool,c,desc,rc,exc,rev,sub,_,_,size,_,bad=q
  if rc or bad:continue
  if app:
   if change and not sub and rev and '--read-only' in c and re.search(r'\.(?:show|search|list|get)_\w+|\bassert\b',c):check=True
   if rev and not sub:change=True
  elif tool=='bash':
   pat={'cancel-async-tasks':r'run_tasks|from run import|test_\w+\.py','circuit-fibsqrt':r'/sim\b|gates\.txt|fib_mod','large-scale-text-editing':r'expected\.csv|apply_macros\.vim','log-summary-date-ranges':r'summary\.csv','raman-fitting':r'results\.json|residual|rmse'}[t]
   if re.search(pat,c,re.I) and re.search(r'\bassert\b|\bdiff\b|\bcmp\b|unittest|pytest|random\.|math\.isclose|==',c) and re.search(r'python|/sim\b|cmp|diff|awk|vim|pytest',c):check=True
 return int(check),len(post),sum(q[5]!=None for q in post),int(any((q[5] or 0)>(a[-1][5] or 0) for q in post))
records=[]
for (t,n),v in G.items():
 assert len(set(x[3]for x in v.values()))==1
 b='AppWorld' if '_' in t else 'TB2.1'
 w=min(len(x[1])for x in v.values())
 for m in M:
  s,a,tok,_=v[m]
  check,post,receipts,changed=stats(t,a)
  assert len({x[3] for x in v.values()})==1
  sh=[q for q in a if q[0]=='bash']
  h=min(sum(q[0]=='bash' for q in x[1]) for x in v.values())
  extra=dict(revision_common=int(any(q[5] for q in a[:w])),submitted_common=int(any(q[6] for q in a[:w])))
  for u in (12,50,999):
   extra['bash_n'+str(u)]=min(h,u)
   extra['bash_error'+str(u)]=sum(q[3]!=0 for q in sh[:min(h,u)])
  passed,total=o[t]['final'][str(n)+m]
  records.append(dict(bench=b,task=t,repeat=n,arm=m,score=s,steps=len(a),tokens=tok,common=w,checks_common=stats(t,a[:w])[0],checks_full=check,post=post,post_receipts=receipts,post_change=changed,passed=passed,total=total,first12_errors=sum(bool(q[3]or q[-1])for q in a[:min(12,w)])))
  records[-1].update(extra)
with open('paired.csv','w',newline='')as f:
 z=csv.DictWriter(f,fieldnames=list(records[0]));z.writeheader();z.writerows(records)
for bench in ['TB2.1','AppWorld']:
 for m in M:
  v=[r for r in records if r['bench']==bench and r['arm']==m]
  sums=lambda k:sum(r[k]for r in v)
  print(bench,m,len(v),[sums(k) for k in ['score','steps','tokens','checks_common','checks_full','post','post_receipts','post_change','first12_errors']],sum(r['post']>0 for r in v),sum(min(12,r['common'])for r in v),[sum(r['score']*r[k] for r in v)for k in ['checks_common','checks_full']])
print('attempts, steps, valid, paired',len(rows),sum(len(r[6])for r in rows),sum(r[5]!=None for r in rows),len(G))
