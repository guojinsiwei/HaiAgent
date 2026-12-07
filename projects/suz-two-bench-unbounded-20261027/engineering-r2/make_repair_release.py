"""Independent engineering repair. Never changes active release or results."""
import hashlib,json,pathlib,re,shutil,subprocess,time
P=pathlib.Path('/data/share/lizh639');M=P/'gui-methods-3x80-20261026/opencua-r1';Q=P/'suz-two-bench-unbounded-20261027'
C=P/'gui-methods-transport-r2-20261027';F=C/'opencua-r1';ST=P/'two-bench-engineering-r2-staging'
assert not (C/'validated.json').exists(),'Do not modify a validated live release'
C.mkdir(exist_ok=True)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,d):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,ensure_ascii=False,indent=2))
def link(p,t):
 if p.is_symlink():
  if p.resolve()==t.resolve():return
  p.unlink()
 if not p.exists():p.symlink_to(t,target_is_directory=t.is_dir())
def put(p,s):
 if p.suffix=='.py':compile(s,str(p),'exec')
 p.write_text(s)
if not F.exists():
 shutil.copytree(M,F,symlinks=True,ignore=shutil.ignore_patterns('runs','logs','preflights','preflight','assets','vm','OSWorld','.venv','archives','secrets','secret','__pycache__','*.pyc','*.qcow2','*.img'))
for n in ['accounting','secrets','.venv','webarena-verified-full.json']:
 link(C/n,M.parent/n)
link(F/'fixed-memory',M/'fixed-memory')
for b in ['osworld','webarena_verified','androidworld']:
 for arm in ['vlaa_gui','asm','agent_s1_fixed']:
  old=M/'environments'/b/arm;new=F/'environments'/b/arm
  for n in ['assets','vm','OSWorld','.venv','secrets','sites']:
   if (old/n).exists():link(new/n,(old/n).resolve())
  link(new/'SUZ',F/'opencua_base')
  for p in new.glob('*.py'):
   put(p,p.read_text().replace(str(M.parent),str(C)))
  if b=='osworld':
   p=new/'environment.py';s=p.read_text()
   s=s.replace("self.client.api.timeout=300","self.client.api.timeout=300\n            self.environment['RAM_SIZE']='6G'")
   s=s.replace("mem_limit='6g'","mem_limit='8g'").replace("'experiment':'gui-methods-opencua-r1'","'experiment':'gui-methods-transport-r2-20261027'")
   s=s.replace("'error':type(exc).__name__}","'error':type(exc).__name__,'detail':str(exc)[:250]}")
   put(p,s)
   p=new/'runtime_guard.py';s=p.read_text();s=s.replace("CONTROL=Path('/data/share/lizh639/opencua-baseline-516-20261026/repair2')",f"CONTROL=Path('{C}/cold-start')").replace('CONTROL.mkdir(exist_ok=True)','CONTROL.mkdir(parents=True,exist_ok=True)').replace('for index in range(6):','for index in range(1):');put(p,s)

for p in [F/'infra/runtime.py',F/'opencua_base/python/runtime.py']:
 s=p.read_text()
 start=s.index('        request = urllib.request.Request(base + "/chat/completions",')
 end=s.index('        try:\n',start)
 s=s[:start]+'''        use_stream=payload.get('stream',self.config.get('stream_responses',False))
        wire={**payload,'stream':use_stream}
        if use_stream:wire['stream_options']={'include_usage':True}
        else:wire.pop('stream_options',None)
        request=urllib.request.Request(base+'/chat/completions',data=json.dumps(wire).encode(),headers=headers,method='POST')
'''+s[end:]
 start=s.index('                if self.config.get(\'stream_responses\',False) and \'text/event-stream\'')
 end=s.index('        except urllib.error.HTTPError',start)
 s=s[:start]+'''                from .transport_response import read_response
                return read_response(response,self.start+self.max_seconds,
                    diagnostic=self.path.parent/'transport-observations.jsonl',secret=key)
'''+s[end:]
 s=s.replace('            raise TransientTransport("model transport failed; charge remains reserved: " + type(exc).__name__) from None','            detail=type(exc).__name__+": "+str(exc)[:180]\n            if key:detail=detail.replace(key,"[REDACTED]")\n            raise TransientTransport("model transport failed; charge remains reserved: " + detail) from None')
 # The one already-authorized transport recovery changes wire format, not task context.
 s=s.replace('                recovered.add(category)\n','                recovered.add(category)\n                if category==\'transport\':payload[\'stream\']=False\n')
 put(p,s);shutil.copy2(ST/'transport_response.py',p.parent/'transport_response.py')
lock=json.loads((F/'release-lock.json').read_text());missing=[]
for name in list(lock['files']):
 p=F/name
 if p.exists():lock['files'][name]=sha(p)
 else:missing.append(name);del lock['files'][name]
for n in ['infra/transport_response.py','opencua_base/python/transport_response.py']:lock['files'][n]=sha(F/n)
lock.update(revised_at=time.time(),revision_reason='Independent response-format compatibility and isolated serialized 6GiB-guest/8GiB-host CPU boot; same algorithms and budget',excluded_non_source_artifacts=missing)
save(F/'release-lock.json',lock)
for name in ['test_transport_response.py','test_runtime_recovery.py','run_validation.py']:
 if (ST/name).exists():shutil.copy2(ST/name,C/name)
save(C/'prepared.json',dict(time=time.time(),source_release=str(M),repair_release=str(F),original_release_unchanged=True,
 cpu_only=True,budget_ledger=str((C/'accounting/budget.sqlite').resolve()),global_limit_cny=5760,task_limit_cny=8,
 model_calls=0,safety='No reuse of previous answers or scores in new task context; never execute partial response or fabricate token usage'))
print(json.dumps(dict(root=str(F),prepared=True,model_calls=0,source_files=len(lock['files']))))
