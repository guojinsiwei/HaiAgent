from pathlib import Path as P
import collections,json,datetime,time
C=collections.Counter
def rd(f):return json.loads(P(f).read_bytes()) if P(f).is_file() else {}
def rows(f):return [json.loads(x) for x in f.read_bytes().splitlines(keepends=True) if x.endswith(b'\n')] if f.is_file() else []
import hashlib,math
plan=rd('design.json')
verified=rd('verified.json')
assert plan['id']==verified['plan']=='2db8aa76096e670ef9364bcdcfa132de1c82184c70a25e5db2a7d7db93694d57'
assert plan['temperature']=={'delta_v4':1.2,'rb':1.2,'high':1.3} and len(plan['points'])==5
regrade=P('maintenance-2257/regrade-4661')
def confirm(g,base):
 raw=rd(base/('evaluation-'+g['grade_id']+'.json'))
 return all(raw.get(k)==g[k] for k in ('task','grade_id','commit','image_id','tests','patch_sha256','status','score','report_sha256'))
for part in ['seed','origin']:
 row=rd(regrade/part/'corrected.json')
 assert row['accepted'] and row['grade']['score']==0 and confirm(row['grade'],regrade/part)
arm_total={a:C() for a in plan['arms']};dependency='83df6cdac5e19ef4c49bbf688f86d62344e86a973efd298a28d5ef3971e45627'
assert len(set(map(tuple,plan['jobs'])))==len(plan['jobs'])==150
handoff=rd('handoff.json')
eligible={tuple(r['job']) for r in handoff.get('retry',[])}
fixes={r['reconciliation']['uid']:r['reconciliation'] for r in handoff.get('retry',[]) if r.get('reconciliation')}
versions=C();temps=C();errors=C();aggregate=C();tasks={};cases=[];missing=[];seen=set();spent=[];alerts=[];active=[]
def check(v,s):
 if not v:alerts.append(s)
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
for j in plan['jobs']:
 k,n,a=j
 assert a in plan['arms']
 pt=next(p for p in plan['points'] if p['id']==k)
 task=pt['task']
 by=tasks.setdefault(task,C())
 ds=sorted((P('runs')/k/str(n)/a).glob('attempt-*'))
 if not ds:aggregate['queued']+=1;continue
 check(len(ds)==1 or len(ds)==2 and tuple(j) in eligible,task+' retry')
 for i,d in enumerate(ds,1):
  final=i==len(ds);nick=task+'/'+a+'/'+str(n)+'/'+str(i)
  z=rd(d/'official.json');fail=rd(d/'interruption.json') or rd(d/'assessment-error.json')
  sol=rd(d/'solved.json');ready=rd(d/'ready.json');ident=rd(d/'audit/device/identity.json')
  meter=rd(d/'meter.json')
  ph=rows(d/'physical.jsonl')
  if ph:
   iso=rd(d/'audit/isolation.json')
   check(iso['solver']['readonly'] and iso['solver']['cache_empty'] and ident['observations']==verified['observations'][k] and ident['solverTemperature']==plan['temperature'][a] and ident['arm']==a and ident['samples']==1 and bool(ident['memory'])==(a=='rb'),nick+' isolation or settings')
   check(ready['image']==pt['image'] and ready['base_patch']==pt['patch'] and ready['history']==pt['history_hash'] and ph[0].get('initial_sha')==verified['inputs'][k+'/'+a],nick+' input')
   aggregate['inputs_checked']+=1
  started={};known=0;requests=0;nonpost=0;cost=[];unknown=0
  for r in ph:
   uid=r['uid']
   if r['event']=='start':
    check(uid not in seen,nick+' duplicate uid')
    started[uid]=r;seen.add(uid);continue
   if not r.get('posted'):
    check(r.get('charge')==0 and r['unknown']==False,nick+' nonpost')
    nonpost+=1;continue
   orig=started.pop(uid,None)
   check(orig and orig['body_sha']==r['body_sha'] and orig['physical']==r['physical'] and r['trial']==rd(d/'job.json')['id'] and r['arm']==a and r['task']==task and r['plan']==plan['id'],nick+' identity')
   check(r['endpoint']=='https://api.deepseek.com/v1/chat/completions' and r['route']['peer']=='offline-peer-8.invalid' and r['route']['fallback'] is False and len(r['route']['origins'])==2,nick+' route')
   fingerprint=tuple(r.get(f) for f in ['requested','returned','version','snapshot','fingerprint'])
   versions[(a,)+fingerprint]+=1
   check(fingerprint[:2]==('deepseek-flash','deepseek-flash') and fingerprint[-1]=='73542ed2c8053d571c85d712aa4ac397' and r.get('request_id'),nick+' model or id')
   check(r['temperature']==(plan['temperature'][a] if r['role']=='solver' else .3) and r['thinking']=='disabled' and not r.get('reasoning_present'),nick+' temperature or reasoning')
   temps[a,r['role'],r['temperature']]+=1
   if r.get('error'):errors[r['error'][:48]]+=1
   requests+=1
   if uid in fixes:
    fix=fixes[uid];known+=fix['known_tokens'];cost.append(fix['calculated_cny'])
    check(r.get('done') and r['usage']['completion_tokens']==0 and r['usage']['total_tokens']==fix['known_tokens'],nick+' empty')
   elif r.get('unknown') or not r.get('done') or not r.get('tokens'):
    missing.append(nick);unknown+=1
   else:
    known+=r['tokens'];cost.append(r['charge'])
  aggregate['posted']+=requests;aggregate['inflight']+=len(started);aggregate['not_posted']+=nonpost
  aggregate['known_tokens']+=known;spent+=cost
  arm_total[a]['all_known_tokens']+=known
  raw_score=z.get('score');corrected=None;raw_id=z.get('grade_id')
  if z:
   sources=list((d/'grades').glob('*/evaluation-'+z['grade_id']+'.json'))
   check(len(sources)==1 and confirm(z,sources[0].parent) and z['image_id']==pt['base_image'] and z['commit']==pt['commit'],nick+' grader')
   case='-'.join(d.parts[-3:])
   if k=='ceadc4ab43676799':
    path=regrade/case/'corrected.json';rec=rd(path)
    if rec:
     g=rec['grade']
     check(rec['accepted'] and rec['plan']==plan['id'] and rec['original_sha256']==sha(d/'official.json') and rec['original_grade_id']==raw_id and rec['dependency_sha256']==dependency and confirm(g,path.parent) and not rec['flags']['collect'] and not rec['flags']['external_module'] and all(g[t]==z[t] for t in ('task','commit','image_id','patch_sha256','status','verifier','wheel_lock','public_metadata_lock')),nick+' regrade')
     aggregate['regraded']+=1;aggregate['changed']+=int(g['score']!=raw_score)
     z.update(g);corrected=sha(path)
   check(final and not fail and not started and not unknown and z['score'] in [0,1] and z['plan']==plan['id'] and [z['point'],z['repeat'],z['arm']]==j and z['patch_sha256']==sha(d/'workspace.diff')==sol['patch_sha'] and z['task']==task,nick+' grade')
   check(meter['solver']<=200 and meter['physical']==requests+nonpost<=400 and sol['tools']<=600 and meter['tokens']==known,nick+' limits or usage')
   check(z['score']==int(not any(z['tests'][t][1] for t in ('FAIL_TO_PASS','PASS_TO_PASS'))),nick+' test')
   state='graded' if k!='ceadc4ab43676799' or corrected else 'await_regrade'
   if state=='graded':
    arm_total[a]['pass']+=z['score'];arm_total[a]['graded_tokens']+=known
   aggregate['passed']+=z['score'];aggregate['graded_tokens']+=known;by['passed']+=z['score']
   aggregate['retry_pass' if i==2 else 'initial_pass']+=z['score']
   if sol['patch_sha']==pt['patch']:aggregate['unchanged']+=1
   if sol['patch_bytes']==0:aggregate['empty']+=1
  elif fail:
   state='interrupted'
   aggregate['format_or_technical_failures']+=1
  else:
   state='grading' if sol else 'running';active.append(nick)
  if final:aggregate[state]+=1;by[state]+=1;arm_total[a][state]+=1
  aggregate['attempts']+=1
  cases.append(dict(task=task,arm=a,repeat=n,point=k,raw_score=raw_score,original_grade=raw_id,grade_id=z.get('grade_id'),corrected=corrected,attempt=i,latest=final,status=state,score=z.get('score') if state=='graded' else None,failure=fail.get('error'),termination=z.get('termination'),turns=meter.get('solver'),tools=sol.get('tools'),tokens=known,missing=unknown,known_cny=round(math.fsum(cost),8),patch_changed=(sol['patch_sha']!=pt['patch']) if sol else None,patch_bytes=sol.get('patch_bytes'),receipt=sha(d/'official.json') if z else None))
out=dict(at=datetime.datetime.now().astimezone().isoformat(),experiment=plan['experiment'],plan=plan['id'],endpoint='https://api.deepseek.com/v1/chat/completions',route='offline-peer-8.invalid',temperature=[list(k)+[v] for k,v in temps.items()],models=[list(k)+[v] for k,v in versions.items()],totals=aggregate,arms=arm_total,by_task=tasks,errors=errors,known_cny=round(math.fsum(spent),8),missing=missing,alerts=alerts,finish=rd('finish.json'),active=active,cases=cases)
print(json.dumps(out,separators=(',',':')))
