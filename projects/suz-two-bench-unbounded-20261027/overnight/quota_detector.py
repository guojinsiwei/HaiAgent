"""Read saved provider errors, hold on explicit insufficient_quota; no requests."""
import json,pathlib,time,os
P=pathlib.Path('/data/share/lizh639');Q=P/'suz-two-bench-unbounded-20261027';DEADLINE=1793140200.0
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
def main():
 control=Q/'control';(control/'quota-detector-process.json').write_text(json.dumps(dict(pid=os.getpid(),deadline=DEADLINE)))
 while time.time()<DEADLINE:
  switch=read(control/'overnight-api-switch.json');cutoff=switch.get('time',time.time()-600)
  # rotate_api archives the resolved hold before removing it. Its mtime closes
  # the tiny gap before the successful-switch receipt is written, so an old
  # quota error cannot immediately re-create the hold during that gap.
  resolved=list(control.glob('provider-hold-resolved-*.json'))
  if resolved:cutoff=max(cutoff,max(p.stat().st_mtime for p in resolved))
  jobs=read(Q/'comparison-jobs.json');state=read(Q/'queue-state.json')
  if isinstance(jobs,list) and not (control/'provider-hold.json').exists():
   for key,row in state.get('rows',{}).items():
    if row.get('stage') not in ('running','engineering_failure'):continue
    job=jobs[int(key)];root=pathlib.Path(row.get('execution_release',str(Q)))
    run=root/'environments'/job['benchmark']/'runs'/job['method']/job['task'] if job['method']=='suz' else root/'environments'/job['benchmark']/job['method']/'runs'/job['method']/job['task']
    for path in run.rglob('transport-error.json'):
     if path.stat().st_mtime<=cutoff:continue
     error=read(path)
     try:detail=json.loads(error.get('message','')).get('error',{})
     except (ValueError,AttributeError):continue
     if error.get('status')==429 and detail.get('type')=='insufficient_quota':
      hold=dict(http_status=429,provider_error_type='insufficient_quota',time=time.time(),reason='Saved provider response explicitly reports quota exhausted',evidence=str(path),queue_key=key,backup_already_switched=bool(switch.get('switched')))
      # Exclusive create avoids overwriting an independently raised hold.
      try:
       with (control/'provider-hold.json').open('x') as handle:json.dump(hold,handle)
      except FileExistsError:pass
      (control/'quota-detector-last.json').write_text(json.dumps(hold))
      break
    if (control/'provider-hold.json').exists():break
  time.sleep(3)
if __name__=='__main__':main()
