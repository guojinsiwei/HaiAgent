"""Join action indices only after annotation. No solver self-reports or grades."""
import csv
from check import *
def labels(pattern,n):
 out={}
 for f in sorted(Path('.').glob(pattern)):
  for line in f.read_text(encoding='utf-8-sig').splitlines():
   if not line.strip():continue
   ident,*rest=line.split('\t')
   assert ident not in out and len(rest)==n+1,(ident,rest)
   out[ident]=[*map(int,rest[:-1]),rest[-1]]
 return out
def export(file,data):
 with Path(file).open('w',encoding='utf-8-sig',newline='') as stream:
  w=csv.DictWriter(stream,fieldnames=list(data[0]))
  w.writeheader()
  w.writerows(data)
def run():
 pairs,pre,rows=read()
 short=labels('labels_*.tsv',2)
 patch=labels('implementation.tsv',2)
 route=labels('routes_*.tsv',4)
 fresh=cohorts(pairs)['new']
 ids={r['blind']for g in fresh.values()for r in g.values()}
 assert set(short)==ids and set(patch)<=ids
 evidence=[]; loops=[]
 for b,d in cohorts(pairs).items():
  windows=[12,32]+([100] if b=='new' else [])
  for w in windows:
   for (task,n),g in d.items():
    for a,seq in window(g,w).items():
     i=g[a]['blind']
     exact,norm,re3,top,nobs=metrics(seq)
     loops.append(dict(batch=b,issue=task,repeat=n,arm=a,blind=i,cap=w,actions=len(seq),
                      duplicate=round(exact*len(seq)),normalized=round(norm*len(seq)),third=round(re3*len(seq)),max_count=top))
     if w!=100:continue
     s,y,why=short[i];e,t,z=patch.get(i,[0,0,''])
     assert 0<=e<=t<=len(seq) and 0<=s<=min(12,len(seq)) and (y==0 or 0<s<=y<=min(12,len(seq)))
     row=dict(issue=task,repeat=n,arm=a,blind=i,source=g[a]['path'],matched=len(seq),first_evidence=s,
              first_dynamic=y,reason=why,implementation=e,check=t,checked=z)
     if task=='4687' and i in route:
      ls=route[i]
      assert all(0<=j<=len(seq)for j in ls[:4])
      row.update(dict(zip(('ufunc','merge','source_variant','option','route_comment'),ls)))
     evidence.append(row)
 export('matched.csv',loops)
 export('annotation.csv',[{**x,**{k:x.get(k,'')for k in ['ufunc','merge','source_variant','option','route_comment']}} for x in evidence])
 for b,w in [('old',32),('new',12),('new',32),('new',100)]:
  print(b,w)
  for a in A:
   data=[x for x in loops if (x['batch'],x['cap'],x['arm'])==(b,w,a)]
   print(a,'n',len(data),'events,exact,norm,third',*(sum(x[k]for x in data)for k in ['actions','duplicate','normalized','third']),
       '10+ same',sum(x['max_count']>=10 for x in data),'max',max(x['max_count'] for x in data))
 print('evidence / dynamic / paired dynamic / intervention / intervention without same-action / tasks')
 for a in A:
  d=[x for x in evidence if x['arm']==a]
  print(a, sum(x['first_evidence']>0 for x in d),sum(x['first_dynamic']>0 for x in d),
     sum(0<x['first_dynamic']<=x['matched']for x in d),sum(x['check']>0 for x in d),sum(x['check']>x['implementation']for x in d))
  for k in sorted(pre):
   t=[x for x in d if x['issue']==k];print(k,len(t),[x['first_dynamic']for x in t],[x['check']for x in t])
  if len(route)==27:
   for w in (12,32,100):
    t=[x for x in d if x['issue']=='4687'];v=[sum(0<x[k]<=w for k in ['ufunc','merge','source_variant','option']) for x in t]
    print(w,v,sum(v),sum(j>=2 for j in v),[sum(0<x[k]<=w for x in t)for k in ['ufunc','merge','source_variant','option']])
  for k in ['first_dynamic','check']:
   print(k,'macro',round(st.mean(st.mean(x[k]>0 for x in d if x['issue']==t) for t in pre),4))
 if len(route)!=27:print('route labels available',len(route))
if __name__=='__main__':run()
