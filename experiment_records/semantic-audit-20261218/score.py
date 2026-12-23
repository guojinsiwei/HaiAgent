"""Offline, stdlib only. Join the locked blind labels to the archived trials."""
from validate import H, labels, validate, load, digest
from collections import Counter,defaultdict
from statistics import mean, median
from math import comb
import random, csv, re, json

def rows(file):
 return [json.loads(l) for l in (H/file).read_bytes().splitlines() if l]
def avg(seq):
 seq=[x for x in seq if x is not None]
 return mean(seq) if seq else None
def save(file,records):
 with (H/file).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,list(records[0]));w.writeheader();w.writerows(records)
def paired(rows):
 pairs=[(a,b) for a,b in rows if a!=None and b!=None]
 if not pairs:return {'n':0}
 a,b=zip(*pairs)
 d=[x-y for x,y in pairs];w=sum(x>0 for x in d);l=sum(x<0 for x in d);n=len(d)
 rng=random.Random(20261218)
 boot=sorted(sum(rng.choices(d,k=n))/n for i in range(10000))
 p=min(1,2*sum(comb(w+l,i) for i in range(min(w,l)+1))/2**(w+l))
 return dict(n=n,delta=mean(a),recuris=mean(b),diff=mean(d),ci=[boot[249],boot[9749]],wins=w,ties=n-w-l,losses=l,sign_p=p)
def timing(folder):
 by={}
 for r in load(folder+'/turns.json'):
  start={};end={};cur=-1
  for j,(k,v) in enumerate(r['hist']):
   if k=='request' and v=='solver':cur=j
   if k=='tool':
    start[v]=cur
    if folder=='extra':end[v]=j
   if k=='tool_end':end[v]=j
  by[r['task'],r['method']]=start,end
 info={}
 for r in rows(folder+'/traces.jsonl'):
  k=r['task'],r['method']
  if k not in by:continue
  start,end=by[k]
  nums=[s['meter'] for s in r['steps'] if not re.match('^Error: (invalid justification|sandbox escalation)',s.get('out') or '',re.I)]
  info[k]=[(start.get(m,-1),end.get(m,10**9)) for m in nums]
 return info
def attach():
 s={}
 for d in ['tb2','extra']:
  for r in load(d+'/manifest.json'):
   if r['score']!=None:s[d,r['task'],r['method']]=r['score']
 for g in load('../longcli-comparison-20261009/public-snapshot.json')['groups']:
  if g['budget']=='small' and g['method'] in ('dsh','recuris_frozen','taco','lats'):
   for r in g['rows']:
    assert r['official_success'] in (0,1)
    s['longcli',r['task'],g['method']]=int(r['official_success'])
   assert sum(int(r['official_success']) for r in g['rows'])==g['official_successes']
 timing_map={'tb2':timing('tb2'),'extra':timing('extra')}
 map_id={}
 for d in ('longcli','tb2','extra'):
  for key,r in load(d+'/mapping.json').items():
   t,m=r['task'],r['method']
   if (d,t,m) in s:map_id[key]=(d,t,m,s[d,t,m],r['n'],timing_map.get(d,{}).get((t,m)))
 return map_id

def grade(v,meta):
 key=v['key'];d,t,m,score,n,times=meta
 assert n==v['n'] and v['task']==t
 if times:assert n==len(times)
 directions=v['d'];ev=v['w'];eff=[e>0 for e,_,_ in ev]
 def allowed(s,u):
  if not times:return True
  return times[s-1][1]<times[u-1][0]
 def opportunity(s,lim):
  return bool(s) and any(allowed(s,i) for i in range(s+1,min(n,s+12,lim)+1))
 windows=[]
 for (a,b),(e,s,u) in zip(v['windows'],ev):
  op=opportunity(s,n)
  credited=int(bool(u and allowed(s,u))) if op else None
  windows.append(dict(dataset=d,task=t,method=m,id=key,start=a,end=b,effective_action=e,source=s,use=u,eligible=int(op),credited=credited,
     timing='no_cue' if not s else 'no_decision' if not op else 'unused' if not u else 'same_batch' if not credited else {'longcli':'semantic_only','extra':'later_solver','tb2':'after_result','legacy':'after_result'}[d]))
 a=windows[0];source=a['source']
 use12=int(bool(a['credited']) and a['use']<=12) if opportunity(source,12) else None
 return dict(dataset=d,task=t,method=m,id=key,n=n,official=score,coverage=mean(x>0 for x in directions),
      effective=mean(eff),reuse=avg(w['credited'] for w in windows),coverage12=mean(0<x<=12 for x in directions),
      effective12=int(eff[0]),reuse12=use12,allwindows=len(ev),valid=sum(eff),unknown=sum(e<0 for e,s,u in ev),
      opportunities=sum(w['eligible'] for w in windows),used=sum(w['credited'] or 0 for w in windows),
      reuse_unchecked=avg(int(u>0) for e,s,u in ev if s),dir1=directions[0],dir2=directions[1],dir3=directions[2],note=v['note']),windows
def aggregate(group):
 fields=('coverage','effective','reuse','coverage12','effective12','reuse12','reuse_unchecked')
 counter=('n','official','allwindows','valid','unknown','opportunities','used')
 return dict(N=len(group),n_reuse=sum(r['reuse']!=None for r in group),n_reuse12=sum(r['reuse12']!=None for r in group),
     median_actions=median(r['n'] for r in group),**{k:sum(r[k] for r in group) for k in counter},
     **{k:avg(r[k] for r in group) for k in fields})
def compare(pairs):
 base={k:paired([(a[k],b[k]) for a,b in pairs]) for k in ('coverage','effective','reuse','coverage12','effective12','reuse12','reuse_unchecked','official')}
 def prefix(r,n):return mean(0<r[k]<=n for k in ['dir1','dir2','dir3'])
 base['equal_length_coverage']=paired([(prefix(a,min(a['n'],b['n'])),prefix(b,min(a['n'],b['n']))) for a,b in pairs])
 return base
def group_by(group):
 result=defaultdict(list)
 for r in group:result[r['method']].append(r)
 return {k:aggregate(v) for k,v in result.items()}
def agreement(data,retest,meta):
 by=defaultdict(list)
 for key,b in retest.items():
  a=data[key]
  assert a['task']==b['task']
  u,w=grade(a,meta[key]);v,q=grade(b,meta[key])
  for col1,col2 in zip(a['d'],b['d']):by['direction'].append((col1>0,col2>0))
  for i,j in zip(w,q):
   by['valid'].append((i['effective_action']>0,j['effective_action']>0))
   by['opportunity'].append((i['eligible'],j['eligible']))
   by['reuse_with_NA'].append((i['credited'],j['credited']))
   if i['eligible'] and j['eligible']:
    by['used_on_common'].append((i['credited'],j['credited']))
    by['source_action'].append((i['source'],j['source']))
    if i['credited'] and j['credited']:by['exact_link'].append(((i['source'],i['use']),(j['source'],j['use'])))
 out={}
 for k,v in by.items():
  n=len(v);a,b=map(Counter,zip(*v));po=mean(x==y for x,y in v);pe=sum(a[x]*b[x] for x in a)/n**2
  out[k]=dict(n=n,match=sum(x==y for x,y in v),rate=po,kappa=(po-pe)/(1-pe) if pe<1 and k not in ['source_action','exact_link'] else None)
 return out
def main():
 data=validate();rep=labels([H/'H/replication.tsv']);meta=attach()
 assert set(meta)==set(data)
 out=[];windows=[]
 for k,v in sorted(data.items()):
  r,w=grade(v,meta[k]);out.append(r);windows.extend(w)
 save('trials.csv',out);save('windows.csv',windows)
 def subset(name):return [r for r in out if r['dataset']==name]
 tb,lo,x=map(subset,['tb2','longcli','extra'])
 xset={r['task'] for r in x}
 assert len(rep)==20 and len(xset)==3
 summary={d:group_by(subset(d)) for d in ['tb2','longcli','extra']}
 summary['longcli_overlap']=group_by([r for r in lo+x if r['task'] in xset])
 lo_ok={r['task'] for r in lo}-{r['task'] for r in lo if r['reuse']==None}
 summary['longcli_all_opportunities']=group_by([r for r in lo if r['task'] in lo_ok])
 summary['agreement']=agreement(data,rep,meta)
 summary['replication_sha']=digest(H/'H/replication.tsv')
 summary['timing']={d:dict(Counter(r['timing'] for r in windows if r['dataset']==d)) for d in ('tb2','longcli','extra')}
 index={(r['task'],r['method']):r for r in tb}
 tasks=sorted(set(t for t,m in index));assert len(tasks)==29
 pairs=[(index[t,'delta'],index[t,'recuris']) for t in tasks]
 summary['comparison']=compare(pairs)
 byscore=defaultdict(list);paired_data=[]
 repindex={k:grade(v,meta[k])[0] for k,v in rep.items()}
 alt=lambda r:repindex.get(r['id'],r)
 summary['replace_replicates']=compare([(alt(a),alt(b)) for a,b in pairs])
 for a,b in pairs:
  byscore[str(a['official'])+str(b['official'])].append((a,b))
  item={'task':a['task']}
  for r in (a,b):
   for k in ('official','n','coverage','effective','reuse','coverage12','effective12','reuse12','id','note'):
    item[r['method']+'_'+k]=r[k]
  paired_data.append(item)
 save('pairs.csv',paired_data)
 summary['by_outcome']={k:group_by([r for p in group for r in p]) for k,group in sorted(byscore.items())}
 summary['common_pass']=compare(byscore['11'])
 summary['split_decisions']=compare(byscore['10']+byscore['01'])
 summary['annotations']={d:dict(trajectory=len(subset(d)),actions=sum(r['n'] for r in subset(d)),windows=sum(r['allwindows'] for r in subset(d))) for d in ('tb2','longcli','extra')}
 (H/'results.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf-8')
 print('All records checked',summary['annotations'],summary['timing'])
 for k,v in summary['comparison'].items():print(k,v['n'],*(round(v[f]*100,2) for f in ['delta','recuris','diff']),[round(e*100,1) for e in v['ci']],v['wins'],v['ties'],v['losses'])
if __name__=='__main__': main()
