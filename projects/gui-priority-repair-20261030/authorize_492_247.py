"""Apply explicit 32 CNY authorization; append two clean priority retries."""
from pathlib import Path
import importlib.util,json,os,signal,sqlite3,subprocess,time
P=Path('/data/share/lizh639');D=P/'gui-priority-repair-20261030';N=P/'kam-yz-engineering-rerun-20261029';R=P/'yz-form-repair-20261030'
def read(p):return json.loads(p.read_text())
def save(p,v):
 p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(v,ensure_ascii=False,indent=2));tmp.replace(p)
tasks=['492','247'];buckets=['webarena_verified/suz/'+t for t in tasks]
compile((D/'priority_dispatch.py').read_text(),str(D/'priority_dispatch.py'),'exec')
with sqlite3.connect(N/'accounting/budget.sqlite',timeout=120) as db:
 db.execute('begin immediate');total=db.execute('select amount from limits where name=?',('total',)).fetchone()[0];assert total==800
 changes=[]
 for bucket in buckets:
  cap=db.execute('select amount from limits where name=?',('bucket:'+bucket,)).fetchone()[0];assert cap in (16,32)
  spent=db.execute('select coalesce(sum(charge),0) from calls where bucket=?',(bucket,)).fetchone()[0]
  db.execute('update limits set amount=32 where name=?',('bucket:'+bucket,));changes.append(dict(bucket=bucket,previous_cap=cap,new_cap=32,spent=spent,remaining=32-spent))
 assert db.execute('select amount from limits where name=?',('total',)).fetchone()[0]==800
 db.commit()
for f in [N/'control/task-budget-overrides.json',P/'yz-priority-repair-20261030/control/task-budget-overrides.json']:
 values=read(f);values.update({b:32 for b in buckets});save(f,values)
receipt=dict(time=time.time(),authorization='User explicitly approved YZ WebArena 492 and 247 cumulative caps of 32 CNY, total unchanged',total_cap=800,historical_charges_retained=True,tasks=changes)
save(D/'history/budget-authorization-492-247-32.json',receipt)
spec=importlib.util.spec_from_file_location('priority',D/'priority_dispatch.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
manifest=read(R/'jobs.json');new=[]
for priority,task in enumerate(tasks,start=-2):
 index=next(i for i,j in enumerate(manifest) if j['benchmark']=='webarena_verified' and j['task']==task)
 old=P/'kam-yz-login-repair-20261030/environments/webarena_verified/runs/suz'/task
 previous=read(old/'result.json');assert previous.get('official_score')!=1 and 'budget' in previous.get('agent_status','').lower()
 output=R/'environments/webarena_verified/runs/suz'/task
 row=dict(method='YZ',benchmark='webarena_verified',task=task,arm='suz',kind='YZ',root=str(R),campaign=str(R),job=index,
  output=str(output),config=str(R/'environments/webarena_verified/model-config.json'),reason='budget_stops_or_holds',stage='pending',authorized_cap_cny=32,
  admission_priority=priority,previous_budget_attempt=dict(output=str(old),result=previous),authorization_receipt=str(D/'history/budget-authorization-492-247-32.json'))
 assert module.ready(row);available,reserve=module.remaining(row);assert available>=reserve
 new.append(row)
pid=read(D/'dispatch-process.json')['pid'];assert str(D/'priority_dispatch.py').encode() in Path('/proc',str(pid),'cmdline').read_bytes()
os.kill(pid,signal.SIGSTOP);committed=False
try:
 state=read(D/'queue-state.json')
 for row in new:
  existing=[x for x in state['jobs'] if x['method']=='YZ' and x['benchmark']=='webarena_verified' and x['task']==row['task']]
  if existing:assert existing[0].get('authorized_cap_cny')==32
  else:
   assert not Path(row['output']).exists();state['jobs'].append(row)
 save(D/'queue-state.json',state);committed=True
finally:
 if not committed:os.kill(pid,signal.SIGCONT)
if committed:
 os.kill(pid,signal.SIGTERM);os.kill(pid,signal.SIGCONT)
 for _ in range(50):
  try:
   if Path('/proc',str(pid),'stat').read_text().rsplit(')',1)[1].split()[0] in ('Z','X'):break
  except FileNotFoundError:break
  time.sleep(.1)
 log=(D/'dispatch.log').open('a');proc=subprocess.Popen(['python3','-u',str(D/'priority_dispatch.py')],cwd=D,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
 save(D/'dispatch-process.json',dict(pid=proc.pid,time=time.time()))
 print(json.dumps(dict(applied=changes,total_cap=800,clean_priority_retries_enqueued=tasks,dispatcher=proc.pid)),flush=True)
