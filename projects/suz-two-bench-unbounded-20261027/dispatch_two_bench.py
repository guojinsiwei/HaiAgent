"""Finite authorized two-benchmark queue, ordinary Python; no GPT scheduler."""
import collections,fcntl,json,math,os,pathlib,shutil,sqlite3,subprocess,time
from repair_admission import effective_release,apply_validated_plan
P=pathlib.Path('/data/share/lizh639');Q=P/'suz-two-bench-unbounded-20261027';M=P/'gui-methods-3x80-20261026/opencua-r1';R=P/'suz-semantic-3bench-20261027';N=P/'suz-v04-android30-20261027';B=P/'opencua-baseline-516-20261026'
PY=B/'osworld-repair2/.venv/bin/python'
def read(p,default=None):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {} if default is None else default
def save(p,v):
 p.parent.mkdir(parents=True,exist_ok=True);t=p.with_suffix('.tmp');t.write_text(json.dumps(v,ensure_ascii=False,indent=2));t.replace(p)
def identity(pid):
 try:
  d=pathlib.Path('/proc')/str(pid);f=(d/'stat').read_text().rsplit(')',1)[1].split()
  if f[0] in ['Z','X']:return None
  return int(f[19])
 except OSError:return None
def foreign_android():
 rows=[]
 for f in pathlib.Path('/proc').glob('[0-9]*/cmdline'):
  try:args=f.read_bytes().split(b'\0')
  except OSError:continue
  if any(str(N/'environments').encode() in x and x.endswith(b'/launch.py') for x in args) and b'--preflight' not in args:
   if identity(int(f.parent.name)) is not None:rows.append(int(f.parent.name))
 return rows
def source_output(j):return effective_release(Q,j,M)/'environments'/j['benchmark']/j['method']/'runs'/j['method']/j['task']
def out(j):return Q/'environments'/j['benchmark']/'runs/suz'/j['task'] if j['method']=='suz' else source_output(j)
def problem(result):
 return result.get('error') or result.get('grading_error') or next((s for s in ['transport failed','incomplete model output','unsupported GUI action','protocol stop','no recovery allowance','SchemaError'] if s in str(result.get('agent_status',''))),'')
def outcome(j):
 r=read(out(j)/'result.json');score=r.get('official_score');error=problem(r)
 if isinstance(score,(int,float)) and math.isfinite(score) and not error:return dict(stage='scored',score=score,status=r.get('agent_status'))
 return dict(stage='engineering_failure',score=score,error=error or read(out(j)/'worker-status.json').get('error') or 'No official result',status=r.get('agent_status'))
def room(j):
 root=R if j['method']=='suz' else M.parent;bucket=j['benchmark']+'/'+j['method']+'/'+j['task']
 with sqlite3.connect('file:'+str(root/'accounting/budget.sqlite')+'?mode=ro',uri=True,timeout=15) as db:
  spent=db.execute('select coalesce(sum(charge),0) from calls where bucket=?',(bucket,)).fetchone()[0]
  limit=db.execute("select amount from limits where name='total'").fetchone()[0];total=db.execute('select coalesce(sum(charge),0) from calls').fetchone()[0]
 return 8-spent,limit-total
def gate(j):
 if j['method']!='suz':return bool(read(effective_release(Q,j,M)/'gates'/(j['benchmark']+'.json')).get('passed'))
 if j['benchmark']=='osworld':
  g=read(Q/'environments/osworld/runtime-ready.json')
  if g.get('passed'):
   import hashlib
   save(Q/'gates/osworld.json',dict(passed=True,model_calls=0,release_sha256=hashlib.sha256((Q/'release-lock.json').read_bytes()).hexdigest(),actual_environment_receipt=g.get('output')))
 return bool(read(Q/'gates'/(j['benchmark']+'.json')).get('passed'))
def command(j):
 root=Q if j['method']=='suz' else effective_release(Q,j,M)
 py=PY if j['method']=='suz' else B/'webarena_verified/.venv/bin/python' if j['benchmark']=='webarena_verified' else M.parent/'.venv/bin/python'
 env=dict(os.environ,PATH=str(PY.parent)+os.pathsep+os.environ.get('PATH',''),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
 if j['method']!='suz':env['PYTHONPATH']=str(root)+':'+str(B/'osworld-repair1/.venv/lib/python3.12/site-packages')
 return [str(py),'-u',str(root/'run_job.py'),'--job',str(j['source_job'])],root,env
def main():
 lock=(Q/'dispatch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 jobs=[j for j in read(P/'gui-deadline600-20261027/jobs.json',[]) if j['benchmark'] in ['osworld','webarena_verified']];assert len(jobs)==400
 state=read(Q/'queue-state.json')
 if not state:
  state=dict(started=time.time(),rows={})
  for i,j in enumerate(jobs):
   row=dict(stage='pending')
   if j['method']!='suz':
    old=read(source_output(j)/'result.json');score=old.get('official_score')
    if isinstance(score,(int,float)) and math.isfinite(score) and not problem(old):row=dict(stage='reused',score=score,source=str(source_output(j)),reason='No observed cap stop; same model/executor/inputs; valid official result',original_result_preserved=True)
   state['rows'][str(i)]=row
  save(Q/'queue-state.json',state)
 save(Q/'comparison-jobs.json',jobs)
 save(Q/'launched.json',dict(time=time.time(),pid=os.getpid(),max_active=8,existing_android_drains=True,original_budget_caps_unchanged=True,authoritative_state=str(Q/'queue-state.json')))
 (Q/'logs').mkdir(exist_ok=True);children={};turn=0
 while True:
  apply_validated_plan(Q,jobs,state,M)
  for key,row in list(state['rows'].items()):
   if row['stage']!='running':continue
   if identity(row['pid'])==row['start_ticks']:continue
   if key in children:
    proc,handle=children.pop(key);proc.poll();handle.close()
   state['rows'][key]={**row,**outcome(jobs[int(key)]), 'finished':time.time()}
  foreign=foreign_android();active=[r for r in state['rows'].values() if r['stage']=='running']
  capacity=read(Q/'control/concurrency.json').get('max_active',8)
  assert isinstance(capacity,int) and 1<=capacity<=64
  held=(Q/'control/provider-hold.json').exists();free=shutil.disk_usage(Q).free/1024**3
  # Eight slots belong to the requested two-benchmark queue. Existing Android
  # attempts drain separately without starting more Android work.
  available=max(0,capacity-len(active))
  groups=[(m,b) for m in ['suz','vlaa_gui','asm','agent_s1_fixed'] for b in ['osworld','webarena_verified']]
  for _ in range(available if not held and not (Q/'STOP').exists() and free>30 else 0):
   chosen=None
   for offset in range(len(groups)):
    group=groups[(turn+offset)%len(groups)]
    choices=[i for i,j in enumerate(jobs) if (j['method'],j['benchmark'])==group and state['rows'][str(i)]['stage']=='pending' and gate(j)]
    if choices:chosen=choices[0];turn=(turn+offset+1)%len(groups);break
   if chosen is None:break
   i=chosen;j=jobs[i];remaining,total=room(j)
   if min(remaining,total)<.8458752:
    state['rows'][str(i)]=dict(stage='budget_held',remaining_cny=remaining,reason='Original cumulative cap cannot reserve next call');continue
   original=out(j)
   if original.exists():
    dest=Q/'historical-attempts'/j['method']/j['benchmark']/j['task']/str(time.time_ns());dest.parent.mkdir(parents=True,exist_ok=True);original.rename(dest)
    provenance=dict(time=time.time(),original=str(original),preserved=str(dest),no_task_hints=True,cumulative_budget_unchanged=True)
    save(dest/'rerun-provenance.json',provenance)
   cmd,cwd,env=command(j);handle=(Q/'logs'/(str(i)+'.log')).open('a');proc=subprocess.Popen(cmd,cwd=cwd,env=env,stdout=handle,stderr=handle,start_new_session=True)
   state['rows'][str(i)]={**state['rows'][str(i)],**dict(stage='running',pid=proc.pid,start_ticks=identity(proc.pid),started=time.time(),original_remaining_cny=remaining,execution_release=str(cwd))}
   children[str(i)]=(proc,handle);save(Q/'queue-state.json',state)
  summary={}
  for m,b in groups:
   selected=[state['rows'][str(i)] for i,j in enumerate(jobs) if j['method']==m and j['benchmark']==b]
   summary[m+'/'+b]=dict(planned=50,scored=sum(x['stage'] in ['scored','reused'] for x in selected),passed=sum(x['stage'] in ['scored','reused'] and x.get('score',0)>=1 for x in selected),stages=dict(collections.Counter(x['stage'] for x in selected)))
  save(Q/'queue-state.json',state)
  save(Q/'status.json',dict(time=time.time(),groups=summary,max_active=capacity,own_active=sum(r['stage']=='running' for r in state['rows'].values()),draining_android_pids=foreign,provider_hold=read(Q/'control/provider-hold.json'),cpu_only=True,gpt_scheduler=False))
  if all(x['stage'] not in ['pending','running'] for x in state['rows'].values()):break
  if (Q/'STOP').exists() and not any(x['stage']=='running' for x in state['rows'].values()):break
  time.sleep(5)
if __name__=='__main__':main()
