from collections import Counter
ARMS=('delta', 'v2', 'v3')
TERMINAL={'done','engineering_failure','historical'}
def initial_rows(names,history):
 if len(names)!=12 or len(set(names))!=12:raise ValueError('Expected 12 unique frozen tasks')
 return [dict(task=t,arm=a,stage='first',job=f'tb2v891-{i+1:02d}-{a}-{t}',state='pending') for i,t in enumerate(names) for a in ARMS[i%3:]+ARMS[:i%3]]
def first_finished(rows):return all(r['state'] in TERMINAL or r['state']=='paused_by_user' for r in rows)
def append_retry_batch(rows):return False
def candidates(rows,active_arms):
 busy=Counter(active_arms);out=[]
 for r in rows:
  if sum(busy.values())>=8:break
  if r['state']=='pending' and busy[r['arm']]<4:out.append(r);busy[r['arm']]+=1
 return out
def finish(row,result):
 row.update(result=result,engineering_clean=bool(result.get('engineering_clean')),state='done' if result.get('engineering_clean') else 'engineering_failure')
def summary(rows):
 return {a:dict(total=len(rr),finished=sum(r['state'] in TERMINAL for r in rr),clean=sum(r.get('engineering_clean',False) for r in rr),
   scored=sum(type(r.get('result',{}).get('reward')) in (int,float) for r in rr),
   engineering_failures=sum(r['state']=='engineering_failure' for r in rr),
   passed=sum(bool(r.get('engineering_clean')) and r.get('result',{}).get('reward')==1 for r in rr)) for a in ARMS for rr in [[r for r in rows if r['arm']==a]]}
