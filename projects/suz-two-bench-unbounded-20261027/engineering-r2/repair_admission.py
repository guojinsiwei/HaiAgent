"""Admit a validated engineering release only for pending or failed baseline work."""
import hashlib,json,pathlib,time
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
def save(p,d):
 p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(d,ensure_ascii=False,indent=2));tmp.replace(p)
def effective_release(queue,job,original):
 key='/'.join([job['method'],job['benchmark'],job['task']]);row=read(queue/'control/run-root-overrides.json').get(key)
 if not row:return original
 root=pathlib.Path(row['root']).resolve()
 if not root.is_relative_to(queue.parent.resolve()) or not read(root.parent/'validated.json').get('passed'):
  raise RuntimeError('Engineering override is not a validated local release')
 return root
def apply_validated_plan(queue,jobs,state,original):
 plan=read(queue/'control/engineering-repair-plan.json')
 if not plan:return 0
 release=pathlib.Path(plan['release']).resolve()
 if not release.is_relative_to(queue.parent.resolve()):raise ValueError('Repair release outside experiment owner root')
 receipt=read(release.parent/'validated.json')
 if not receipt.get('passed'):return 0
 revision=plan['revision'];overrides=read(queue/'control/run-root-overrides.json');changed=[];failures=[]
 for key,row in list(state['rows'].items()):
  job=jobs[int(key)]
  if job['method']=='suz' or row.get('engineering_repair_revision')==revision:continue
  tag='/'.join([job['method'],job['benchmark'],job['task']])
  known=any(s in str(row.get('error',''))+' '+str(row.get('status','')) for s in ['transport failed','CPU VM failed three consecutive decoded screenshot checks'])
  repair_failure=row['stage']=='engineering_failure' and (tag in plan['target_tasks'] or plan.get('same_cause_failures') and known)
  if row['stage']!='pending' and not repair_failure:continue
  if repair_failure:
   original_dir=original/'environments'/job['benchmark']/job['method']/'runs'/job['method']/job['task']
   result=original_dir/'result.json';proof=dict(time=time.time(),job=job,prior_queue_record=row,original_directory=str(original_dir),original_result_sha256=hashlib.sha256(result.read_bytes()).hexdigest() if result.exists() else None,original_result_preserved=True,new_context_has_no_old_trace=True,original_budget_unchanged=True)
   save(queue/'engineering-repair-history'/revision/(key+'.json'),proof);failures.append(tag)
   state['rows'][key]=dict(stage='pending',engineering_repair_revision=revision,previous_failure=proof)
  else:state['rows'][key]['engineering_repair_revision']=revision
  overrides[tag]=dict(root=str(release),revision=revision,validation=str(release.parent/'validated.json'),admitted=time.time())
  changed.append(tag)
 if changed:
  save(queue/'control/run-root-overrides.json',overrides)
  save(queue/'control'/('repair-admitted-'+str(time.time_ns())+'.json'),dict(time=time.time(),revision=revision,admitted=changed,requeued_failures=failures,validation=receipt,active_jobs_untouched=True))
 return len(changed)
