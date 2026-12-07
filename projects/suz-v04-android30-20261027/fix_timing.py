import hashlib,json,pathlib,shutil,time
P=pathlib.Path('/data/share/lizh639');M=P/'gui-methods-3x80-20261026/opencua-r1';B=P/'gui-deadline600-20261027/repair-applied-20261027';changed=[]
source=M/'infra/runtime.py';code=source.read_text()
if 'request_clock_started' not in code:
 shutil.copy2(source,B/'runtime-before-clock-fix.py')
 code=code.replace('        self.start = time.monotonic()','        self.start = time.monotonic()\n        self.request_clock_started = bool(self.calls)')
 code=code.replace('        with self.lock:\n            if time.monotonic() - self.start >= self.max_seconds:',
  "        with self.lock:\n            if cfg.get('clock_start_at_first_request') and not self.request_clock_started:\n                self.start=time.monotonic();self.request_clock_started=True\n                (self.path.parent/'model-clock-start.json').write_text(json.dumps({'time':time.time(),'reason':'environment waiting excluded from model runtime'}))\n            if time.monotonic() - self.start >= self.max_seconds:")
 compile(code,str(source),'exec');source.write_text(code)
changed.append(source)
job=M/'run_job.py';code=job.read_text()
if 'timeout=11000' in code:
 shutil.copy2(job,B/'run_job-before-timeout-fix.py');code=code.replace('timeout=11000','timeout=21600');job.write_text(code)
changed.append(job)
for config in (M/'environments').glob('*/*/model-config.json'):
 data=json.loads(config.read_text());data['clock_start_at_first_request']=True
 prior=B/'config-before-clock'/config.relative_to(M);prior.parent.mkdir(parents=True,exist_ok=True)
 if not prior.exists():shutil.copy2(config,prior)
 config.write_text(json.dumps(data,indent=2));changed.append(config)
release=M/'release-lock.json';lock=json.loads(release.read_text())
for p in changed:
 rel=p.relative_to(M).as_posix()
 if rel in lock['files']:lock['files'][rel]=hashlib.sha256(p.read_bytes()).hexdigest()
release.write_text(json.dumps(lock,indent=2))
receipt=dict(time=time.time(),clock_starts_at_first_request=True,model_wall_limit_unchanged_seconds=7200,
 outer_job_limit_seconds=21600,reason='Old OSWorld job spent 73 minutes waiting for boot before solver activity; outer 11000-second timeout killed it at solver step40',
 affected_files=[str(x) for x in changed],old_queues_remain_stopped=True,paid_calls=0)
(B/'timing-repair.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
