"""Finish only the remaining matched WebArena bare OpenCUA tasks."""
from pathlib import Path
import collections,fcntl,hashlib,importlib.util,json,os,shutil,sqlite3,subprocess,time
R=Path(__file__).resolve().parent;P=R.parent;SOURCE=P/'bare-form-repair-20261030';B=P/'opencua-matched100-20261030';PY=P/'opencua-baseline-516-20261026/webarena_verified/.venv/bin/python'
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
def save(p,v):
 p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(v,ensure_ascii=False,indent=2));tmp.replace(p)
def identity(pid):
 try:
  v=Path('/proc',str(pid),'stat').read_text().rsplit(')',1)[1].split();return int(v[19]) if v[0] not in ('Z','X') else None
 except (OSError,ValueError):return None
def live(j):return j.get('start_ticks') is not None and identity(j.get('pid'))==j['start_ticks']
def budget(j):
 with sqlite3.connect('file:'+str(B/'accounting/budget.sqlite')+'?mode=ro',uri=True,timeout=60) as db:
  limits=dict(db.execute('select name,amount from limits'));bucket='webarena_verified/opencua_baseline/'+j['task'];assert limits['total']==800 and limits['bucket:'+bucket]==8
  spent=db.execute('select coalesce(sum(charge),0) from calls where bucket=?',(bucket,)).fetchone()[0];total=db.execute('select coalesce(sum(charge),0) from calls').fetchone()[0]
 cfg=read(SOURCE/'environments/webarena_verified/model-config.json');reserve=(cfg['max_input_tokens']*cfg['input_cny_per_million']+cfg.get('max_billable_output_tokens',cfg['max_output_tokens'])*cfg['output_cny_per_million'])/1e6
 return min(8-spent,800-total),reserve
def main():
 lock=(R/'dispatch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 assert read(R/'old-experiments-stopped.json').get('passed')
 spec=importlib.util.spec_from_file_location('bare_gate',SOURCE/'release_gate.py');gate=importlib.util.module_from_spec(spec);spec.loader.exec_module(gate);verified=gate.verify()
 assert read(SOURCE/'gates/webarena_verified.json')['release_sha256']==verified['release_sha256']
 inventory=read(R/'web-cohort-inventory.json');assert len(inventory['rows'])==50
 state=read(R/'queue-state.json') or dict(started=time.time(),rows=[{**r,'stage':'pending','output':r['new_output']} for r in inventory['rows'] if not r['complete']])
 canaries={'690','184'};children={};(R/'logs').mkdir(exist_ok=True);(R/'task-temporary').mkdir(exist_ok=True)
 while True:
  for j in state['rows']:
   if j['stage']!='running' or live(j):continue
   child=children.pop(j['task'],None)
   if child:child[0].poll();child[1].close()
   out=Path(j['output']);result=read(out/'result.json');worker=read(out/'worker-status.json');dep=read(out/'deployment.json');score=result.get('official_score');status=str(result.get('agent_status',''));error=result.get('error') or result.get('grading_error') or worker.get('error') or dep.get('error')
   stage='scored' if isinstance(score,(int,float)) and not error else 'engineering_failure'
   if 'budget' in status.lower() or 'reserve next' in status.lower():stage='budget_held'
   j.update(stage=stage,score=score,error=error,agent_status=status,finished=time.time())
  proofs={}
  for j in state['rows']:
   if j['task'] not in canaries:continue
   f=Path(j['output'])/'cost-ledger.jsonl'
   if not f.exists():continue
   records=[]
   for line in f.read_text().splitlines():
    try:records.append(json.loads(line))
    except ValueError:pass
   settled=[r for r in records if r.get('status')=='settled']
   if settled:
    cfg=read(Path(j['output'])/'run-config.json');assert cfg['mode']=='opencua_baseline' and all(r.get('role')=='solver' for r in records) and not (Path(j['output'])/'controller.json').exists()
    proofs[j['task']]=dict(settled=len(settled),only_solver=True,no_controller=True)
  ready=set(proofs)==canaries
  if ready:save(R/'live-canary-proof.json',dict(passed=True,time=time.time(),tasks=proofs))
  active=[j for j in state['rows'] if j['stage']=='running' and live(j)];slots=12-len(active)
  mem=int(next(x.split()[1] for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')))/1024**2
  for j in sorted(state['rows'],key=lambda j:(j['task'] not in canaries,j['index'])):
   if slots<=0 or (R/'STOP').exists() or mem<40 or shutil.disk_usage(R).free/1024**3<40:break
   if j['stage']!='pending':continue
   available,reserve=budget(j);j['remaining_cny']=available
   if available<reserve:j.update(stage='budget_held',error='User retained cumulative 8 CNY cap; insufficient reservation');continue
   if not ready and j['task'] not in canaries:continue
   assert not Path(j['output']).exists(),'Preserve every prior attempt'
   env=dict(os.environ,CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',PYTHONPATH=str(P/'private-network-ipam-r7-20261028'),SUZ_PRIVATE_IPAM='1',TMPDIR=str(R/'task-temporary'),TMP=str(R/'task-temporary'),TEMP=str(R/'task-temporary'))
   log=(R/'logs'/(j['task']+'.log')).open('a');child=subprocess.Popen([str(PY),'-u',str(SOURCE/'run_job.py'),'--job',str(j['index'])],cwd=SOURCE,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
   j.update(stage='running',pid=child.pid,start_ticks=identity(child.pid),started=time.time());children[j['task']]=(child,log);slots-=1;save(R/'queue-state.json',state)
  scored=[j for j in state['rows'] if j['stage']=='scored'];correct=sum(r['complete'] and r['score']==1 for r in inventory['rows'])+sum(j.get('score')==1 for j in scored);completed=sum(r['complete'] for r in inventory['rows'])+len(scored)
  save(R/'queue-state.json',state);save(R/'status.json',dict(time=time.time(),method='bare OpenCUA-flow + GLM-5.3-Flash',benchmark='webarena_verified',correct=correct,completed=completed,total=50,stages=dict(collections.Counter(j['stage'] for j in state['rows'])),max_active=12,canaries_verified=ready,memory_available_gib=round(mem,1),total_cap_cny=800,task_cap_cny=8))
  if not any(j['stage'] in ('pending','running') for j in state['rows']):break
  time.sleep(10)
if __name__=='__main__':main()
