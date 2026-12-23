import json,statistics,collections,math
from collections import Counter
rr=json.load(open('audit-telemetry.json',encoding='utf-8-sig'))
def name(r):return r['t'].split('-')[1][:7] if r['t'].startswith('instance_') else r['t']
D,R=[{name(r):r for r in rr if r['l']==a} for a in ['delta','recuris']]
P=[k for k in D if D[k]['score']!=None and R[k]['score']!=None]
def src(r,role=None):return [x for x in r['req'] if role==None or (x[1]=='solver')==role]
def tok(q):return sum(sum(x[2:6]) for x in q)
def ev(r,e):return [y for t,k,y in r['kz'] if k==e]

import csv,pathlib
man=json.load(open('manifest.json',encoding='utf-8-sig'))
cfg=man['configuration']
index={x['job']:x for x in man['jobs']}
assert len(D)==len(R)==25 and D.keys()==R.keys() and len(P)==25
def suite(k):return index[D[k]['job']]['row']['benchmark']
def action(g):
 if not g:return 'no_tool'
 if set(g)<=set(['read','grep','glob','read_image']):return 'read'
 if set(g)=={'kz_history'}:return 'history'
 if set(g)=={'bash'}:return 'bash'
 if set(g)<=set(['edit','write']):return 'write'
 if set(g)=={'recuris_verify'}:return 'verify'
 return 'other'
def units(r):
 s=src(r,True);steps=r['steps'];ts=r['tools']
 if len(s)!=len(steps):
  # One rejected tool JSON and its metered retry correspond to one DSH step.
  assert name(r)=='polyglot-rust-c' and r['l']=='recuris' and len(s)==len(steps)+1
  i=next(i for i,x in enumerate(s) if x[6]);yield 'retry',sum(s.pop(i-1)[2:6])
 assert len(steps)==len(s)
 prev=0
 for (n,v),x in zip(steps,s):
  assert v==sum(x[2:6]) and prev<=n
  yield action([z[0] for z in ts[prev:n]]),v
  prev=n
 assert prev==len(ts)
def detail(r):
 k=name(r);a=index[r['job']];assert r['source']==cfg[r['l']] and a['label']==r['l']
 assert r['events']['request']==r['events']['settlement_accepted']==r['events']['llm_identity']==len(src(r))
 s=src(r,True)
 h=ev(r,'history_read')
 to=r['tools']
 cut=next((t for t,e,y in r['kz'] if e=='completion_intent'),None)
 after=[x for x in src(r) if cut and x[0]>=cut]
 reads=[z for z in to if z[0]=='read']
 steps=list(units(r))
 assert sum(v for a1,v in steps)==tok(s)
 rec=dict(task=k,benchmark=suite(k),arm=r['l'],job=r['job'],score=r['score'],tokens=tok(src(r)),requests=len(src(r)),solver_calls=len(s),solver_tokens=tok(s),aux_tokens=tok(src(r,False)),uncached=sum(x[2] for x in src(r)),cache_read=sum(x[3] for x in src(r)),output=sum(x[4] for x in src(r)),tools=len(to),reads=len(reads),same_file_rereads=len(reads)-len({z[4] for z in reads}),same_tool_arguments=len(to)-len({tuple(z[:2]) for z in to}),read_parsed=r['linecheck'][0],read_lines=r['linecheck'][1],repeated_lines=r['linecheck'][2],all_lines_seen=r['linecheck'][3],history=len(h),same_page=len(h)-len(set(map(tuple,h))),first_finish_after_solver=sum(x[0]<cut for x in s) if cut else None,post_finish_tokens=tok(after) if cut else None,monitor=len(ev(r,'monitor_review')),stalled=ev(r,'monitor_review').count('stalled'),switches=len(ev(r,'semantic_route_switched')),critics=sum(x[1]=='critic' for x in src(r)),completion_intents=len(ev(r,'completion_intent')),last_review=(ev(r,'completion_review') or [''])[ -1])
 assert rec['uncached']+rec['output']+rec['cache_read']==rec['tokens']
 for act in ['read','history','write','bash','verify','other','no_tool','retry']:
  rec[act+'_steps']=sum(a1==act for a1,v in steps)
  rec[act+'_tokens']=sum(v for a1,v in steps if a1==act)
 return rec
records=[detail(a[k]) for k in P for a in (D,R)]
def journal(filename):
 return {item[0]:item[-1] for item in map(json.loads, pathlib.Path(filename).read_text(encoding='utf-8-sig').splitlines())}
jh=journal('history-counts.jsonl')
jr=journal('read-counts.jsonl')
snapshot=json.load(open('snapshot.json',encoding='utf-8-sig'))
assert len(jh)==25 and len(jr)==50 and len(records)==50
for rec in records:
 jid=rec['job']
 record=next(x for x in snapshot['rows'] if x['job']==jid)
 assert record['tokens']==rec['tokens'] and record['score']==rec['score']
 for tool,table in [('read',jr),('history',jh)]:
  c=table.get(jid,{})
  assert c.get('append',0)==rec['reads' if tool=='read' else 'history']
  for field in ['replace','repeat','after_replace','immediate']:
   rec[tool+'_'+field]=c.get(field,0)
with open('paired-audit.csv','w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=list(records[0]));w.writeheader();w.writerows(records)
def sums(A,keys):
 sub=[x for x in records if x['task'] in keys and x['arm']==A]
 return {field:sum((x[field] or 0) for x in sub) for field in records[0] if field not in ['task','benchmark','job','arm','last_review']}
groups={'all':P,'common':[k for k in P if D[k]['score']==R[k]['score']==1],'failboth':[k for k in P if D[k]['score']==R[k]['score']==0],'deltaonly':[k for k in P if D[k]['score']>R[k]['score']],'recurisonly':[k for k in P if D[k]['score']<R[k]['score']],'clean':[k for k in P if k not in ('path-tracing','ap1400_2_hw26')]}
groups.update({b:[k for k in P if suite(k)==b] for b in sorted(set(map(suite,P)))})
result={}
for g,keys in groups.items():
 a,b=[sums(l,keys) for l in ('delta','recuris')]
 result[g]=dict(n=len(keys),delta=a,recuris=b)
 print(g,len(keys),*[a[k] for k in ('score','tokens','solver_calls','solver_tokens','post_finish_tokens')],*[b[k] for k in ('score','tokens','solver_calls','solver_tokens')],a['tokens']-b['tokens'])
print('Task count higher cost',sum(tok(src(D[k]))>tok(src(R[k])) for k in P))
for arm,A in zip(('delta','recuris'),(D,R)):
 print(arm,result['all'][arm])
 q=[x for k in P for x in src(A[k])]
 for role in sorted(set(x[1] for x in q)):
  t=[x for x in q if x[1]==role];print(role,len(t),tok(t))
pathlib.Path('paired-summary.json').write_text(json.dumps(result,indent=2),encoding='utf-8')

def next_actions(trigger):
 stats=Counter()
 for r in D.values():
  for i,(t,e,y) in enumerate(r['kz']):
   if e!='semantic_route_switched' or (trigger and y[2]!=trigger):continue
   nxt=[]
   for _,n,b in r['kz'][i+1:]:
    if n=='semantic_route_switched':break
    if n=='history_read':nxt.append('history')
    elif n=='outcome':nxt.append(b[0])
   stats['switches']+=1
   stats['three_reads']+=int(len(nxt)>=3 and set(nxt[:3])<=set(['read','grep','glob','history','read_image']))
 return stats
print('after switch',next_actions(None),next_actions('monitor_stalled'))
for arm in (D,R):
 for k in P:
  assert index[D[k]['job']]['row']==index[R[k]['job']]['row']
  assert (arm[k]['pt'] or {'score':1})['score']==1
print('paired read overlap')
for k in ('all','common','recurisonly'):
 for a in ('delta','recuris'):
  v=result[k][a];print(k,a, [v[z] for z in ['read_lines','repeated_lines','read_steps','history_steps','read_tokens','history_tokens']])
