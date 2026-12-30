from measure import *
import itertools
rs,seeds,times=load()
pairs=triples(rs)
def output(name,rows):
 with open(name,'w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
routes={}
for f in P('.').glob('routes_*.tsv'):
 for uid,d,c in csv.reader(f.open(encoding='utf-8-sig'),delimiter='\t'):
  assert uid not in routes and c in ('P','V','D','0')
  routes[uid]=(d,c)
rows=list(csv.DictReader(open('verified.csv',encoding='utf-8-sig')))
assert len(routes)==len(rows)==len({x['uid']for x in rows})==291
def chain(acts,t,first):
 if first<=0 or first>len(acts):return False
 edited=False
 for tool,i,s,o,h in acts[first:]:
  if edited and tool=='bash' and testrun(t,i.get('command',''),o):return True
  if change(tool,i,o)=='prod':edited=True
 return False
for x in rows:
 t=x['task'].split('-')[-1]
 z=rs[x['uid']];act=z['actions'];q=int(x['first']);d,c=routes[x['uid']]
 assert (q==0)==(c=='0')==(d=='无'),x['uid']
 x.update(direction=d,category=c,matched_category=c if int(x['early']) else '0',evidence_step=q if int(x['early'])else '',matched_direction=d if int(x['early'])else '')
 for suffix,n in [('matched50',int(x['window50'])),('matchedall',min(len(y['actions'])for y in pairs[x['task'],int(x['n'])].values())),('full',len(act))]:
  x['sequence_'+suffix]=int(chain(act[:n],t,q))
  x['probe_chain_'+suffix]=int(x['sequence_'+suffix] and c=='P')
  x['recheck_'+suffix]=metrics(act[:n],t)['retest']
 x['match_length']=min(len(y['actions'])for y in pairs[x['task'],int(x['n'])].values())
 x['source_prefix']=z['obs']
 x['temperature']=1.3 if x['arm']=='high' else 1.2
 x['posted']=sum(i[-1]for i in z['models'])
output('branches.csv',rows)
def stats1(s):
 b=[x for x in s if x['matched_category']!='0'];p=[x for x in b if x['category']=='P']
 def uniq(r):return len(set((x['task'],x['direction']) for x in r))
 def agg(k):return sum(int(x[k]) for x in s)
 return dict(n=len(s),new=len(b),P=len(p),D=sum(x['category']=='D'for x in b),V=sum(x['category']=='V'for x in b),directions=uniq(b),probe_directions=uniq(p),
  early6=sum(int(x['first'])<=6 for x in b),active6=sum(int(x['first'])<=6 for x in p),
  **{k:agg(k)for k in ['retest25','retest50','recheck_matchedall','retestall','sequence_matched50','sequence_matchedall','sequence_full','probe_chain_matched50','probe_chain_matchedall','probe_chain_full','repeat50','repeatall','actionsall','official','posted']})
out=[]
for scope,r in [('total',rows),('no_retry',[x for x in rows if not int(x['any_retry'])]),('at_least12',[x for x in rows if int(x['window12'])==12]),('original',[x for x in rows if x['batch']=='original']),('extra',[x for x in rows if x['batch']=='extra'])]+[(t,[x for x in rows if x['task']==t]) for t in sorted(set(x['task'] for x in rows))]:
 for arm in A:
  out.append(dict(scope=scope,arm=arm,**stats1([x for x in r if x['arm']==arm])))
output('summary.csv',out)
div=[]
for scope,r in [('total',rows),('no_retry',[x for x in rows if not int(x['any_retry'])]),('at_least12',[x for x in rows if int(x['window12'])==12])]:
 for arm in A:
  detail=[]
  for task in sorted({x['task']for x in r}):
   g=[x for x in r if x['arm']==arm and x['task']==task]
   counts=co.Counter()
   for i,j in itertools.combinations(g,2):
    counts['pairs']+=1
    if not (int(i['early']) and int(j['early'])):continue
    counts['both_new']+=1
    counts['distinct_new']+=int(i['direction']!=j['direction'])
    if i['category']==j['category']=='P':
     counts['both_probes']+=1
     counts['distinct_probes']+=int(i['direction']!=j['direction'])
   detail.append(dict(scope=scope,task=task,arm=arm,**{k:counts[k]for k in ['pairs','both_new','distinct_new','both_probes','distinct_probes']}))
  div.append(dict(scope=scope,task='total',arm=arm,**{k:sum(z[k]for z in detail)for k in list(detail[0])[3:]}))
  div.extend(detail)
output('diversity.csv',div)
print(' '.join(out[0].keys()))
for r in out[:15]:print(*r.values())
print('direction change if drop any single task: tasks leading - ties - behind; min/max differences')
for k in ['new','P','directions','probe_directions','retest50','retestall','sequence_matched50','probe_chain_matched50','probe_chain_full']:
 print(k,end=' ')
 for a,b in [('rb','delta_v4'),('delta_v4','high'),('rb','high')]:
  v=[i[k]-j[k]for i,j in zip([x for x in out[15:] if x['arm']==a],[x for x in out[15:] if x['arm']==b])]
  print((sum(x>0 for x in v),v.count(0),sum(x<0 for x in v)),(sum(v)-max(v),sum(v)-min(v)),end=' ')
 print()
gym=[]
for (t,n),g in pairs.items():
 if g['rb']['group']!='gym':continue
 for a,z in g.items():
  gym.append(dict(snapshot=times[-1],task=t,n=n,arm=a,uid=z['blind'],available_steps=len(z['actions']),common_steps=min(len(x['actions'])for x in g.values()),scored=int(z['score'] is not None),audit_path=z['audit_path']))
if gym:output('gym_snapshot.csv',gym)
