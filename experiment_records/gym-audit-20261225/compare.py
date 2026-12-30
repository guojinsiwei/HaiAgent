"""Reconcile final graded runs. All inputs are read-only local audit extracts."""
from data import *
def csvread(p):return list(csv.DictReader(open(p,encoding='utf-8-sig')))
events={(x['task'],x['n']):x['events'] for x in map(json.loads,gzip.open('events.jsonl.gz'))}
actors={(x['task'],int(x['n'])):x for x in csvread('actors.csv')}
grades={(x['task'],int(x['repeat']),x['arm']):x for x in csvread('grade_check.csv')}
assert len(docs)==len(grades)==291 and set(full)==set(actors) and len(full)==93
rows=[];accepted=[];allroles=[];subs=[]
for (t,n),g in sorted(full.items()):
 a=actors[t,n]
 ev=events[t,n]
 ee=lambda k:[x for x in ev if x['event']==k]
 reviews=ee('critic_review')
 assert sum(r['accepted'] for r in reviews)==int(a['critic_accepted'])
 assert len(ee('completion_advisory'))==int(a['completion_advisory'])
 s=scores(g)
 for r in reviews:
  if not r['accepted']:continue
  cmds=[c.split("'description':")[0]for c in r['commands']]
  paths=sorted(set(f for f in g[D]['files'] if f.endswith('.py')and any(f in c for c in cmds)))
  accepted.append(dict(task=t,n=n,official=s[0],explicit_path_overlap=int(bool(paths)),files='|'.join(paths),when=r['time'],source=a['source']))
 flag='all_failed'if s=='000' else 'all_passed' if s=='111' else 'delta_behind' if s[0]=='0' else 'delta_ahead_of_one_or_both'
 row=dict(task=t,n=n,pattern=flag,delta=int(s[0]),high=int(s[1]),rb=int(s[2]))
 for arm in A:
  v=g[arm]; grade=grades[t,n,arm]
  assert v['score']==int(grade['official'])==int(a[arm])
  assert v['sol']['tokens']==sum(x[2]for x in v['ledger'])==int(grade['tokens'])
  row[arm+'_turns']=v['sol']['turns'];row[arm+'_tokens']=v['sol']['tokens'];row[arm+'_attempt']=v['attempt']
  row[arm+'_target_pass']=int(grade['target_pass']);row[arm+'_target_fail']=int(grade['target_fail'])
  row[arm+'_regressions']=int(grade['new_compat_fail'])
  row[arm+'_limit']=int(bool(v['sol']['limit']))
  row[arm+'_path']=v['audit_path']
 row.update({k:int(a[k]) for k in 'semantic_route_switched switch_window stalled critic_review critic_accepted completion_advisory tokens_after_advice'.split()})
 row['prior_failures']=int(grades[t,n,D]['original_compat_fail'])
 rows.append(row)
for arm in A:
 ll=[r for z in cases(arm)for r in z['ledger']]
 for role in ['all']+sorted(set(r[0]for r in ll)):
  L=[r for r in ll if role=='all'or r[0]==role]
  allroles.append(dict(arm=arm,role=role,requests=len(L),tokens=sum(r[2]for r in L),prompt=sum(r[3]for r in L),
   output=sum(r[4]for r in L),cache_hits=sum(r[5]for r in L),tokens_per_call=round(st.mean(r[2]for r in L),1)))
for tag,rr in [('all',rows),('no_preexisting_failure',[r for r in rows if not r['prior_failures']]),('first_attempt',[r for r in rows if all(r[a+'_attempt']==1 for a in A)]),('no_turn_limit',[r for r in rows if all(not r[a+'_limit']for a in A)]),('except_conan_bokeh',[r for r in rows if not r['task'].endswith(('-10408','-13422'))])]+[(name(t),[r for r in rows if r['task']==t])for t in sorted(tasks)]:
 q=dict(scope=tag,n=len(rr),**{k:sum(r[k]for r in rr)for k in ('delta','high','rb','delta_v4_tokens','high_tokens','rb_tokens','critic_accepted','tokens_after_advice')})
 subs.append(q)
 if len(rr)>5:print(q)
print('critic: total accept, changed path, accepted passes',len(accepted),sum(x['explicit_path_overlap']for x in accepted),sum(int(x['official'])for x in accepted))
print('on losses',[(name(r['task']),r['n'],r['critic_accepted'])for r in rows if r['pattern']=='delta_behind'])
print('role versions',set(tuple(m[:-1])for a in A for z in cases(a)for m in z['models']))
save('paired.csv',rows);save('accepted.csv',accepted);save('roles.csv',allroles);save('tasks.csv',subs)
