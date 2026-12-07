from pathlib import Path
from types import SimpleNamespace as NS
import asyncio,hashlib,json,subprocess,sys,time,traceback
ROOT=Path('/mnt/sdb/home/lizh639/tb2-hld-v7-iteration-paired8-4322b7a736c3-3e7f24f4f393')
TASK, ARM = sys.argv[1:]
assert (TASK, ARM) in {('polyglot-c-py','hld-new'),('chess-best-move','hld-old')}
OUT=ROOT/'maintenance'/'original-submission-rescore-7200'/TASK
OUT.mkdir(parents=True,exist_ok=False)
sys.path.insert(0,str(ROOT))
from verifier_setup import prepare_verifier,verifier_network,validate_test_report
def save(data):
 p=OUT/'status.tmp';p.write_text(json.dumps(data,indent=2));p.replace(OUT/'status.json')
def run(args,**kw):return subprocess.run(args,check=True,capture_output=True,text=True,**kw)
class Environment:
 async def upload_file(self,source,target):
  await asyncio.to_thread(run,['docker','cp',str(source),CID+':'+target])
 async def exec(self,command,user='root',timeout_sec=600,env=None):
  args=['docker','exec','-u',user]
  for k,v in (env or {}).items():args+=['-e',k+'='+v]
  args += [CID,'bash','-c',command]
  try:
   r=await asyncio.to_thread(subprocess.run,args,capture_output=True,text=True,timeout=timeout_sec)
  except subprocess.TimeoutExpired:raise TimeoutError('Verifier command exceeded original timeout')
  return NS(return_code=r.returncode,stdout=r.stdout,stderr=r.stderr)

async def main():
 global CID
 row=next(r for r in json.loads((ROOT/'health.json').read_text())['rows'] if r['task']==TASK and r['arm']==ARM and r['result']['exception_type']=='VerifierTimeoutError')
 trial=Path(row['result']['trial']);snap=json.loads((trial/'submission-snapshot.json').read_text())
 assert snap['before_verifier'] and snap['attempt_id']==row['attempt_id']
 image=json.loads(run(['docker','image','inspect',snap['image_id']]).stdout)[0]
 assert image['Id']==snap['image_id']
 task=ROOT/'dependencies/official/tasks'/TASK
 def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
 hashes={str(p.relative_to(task)):sha(p) for p in (task/'tests').rglob('*') if p.is_file()}
 sealed=json.loads((ROOT/'dependencies/ready.json').read_text())['files']
 assert hashes and all(sealed['official/tasks/'+TASK+'/'+n]==h for n,h in hashes.items())
 state={'state':'preparing','original_trial':str(trial),'image_id':snap['image_id'],'attempt_id':row['attempt_id'],
        'model_calls':0,'timeout_seconds':7200,'cpus':1,'memory_bytes':2147483648,'test_hashes':hashes,
        'started_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())}
 save(state)
 CID=None
 try:
  CID=run(['docker','create','--name','hld-v7-rescore-'+TASK+'-'+snap['attempt_id'][:10],'--cpus','1','--memory','2g',
           '--network','bridge','--workdir','/app','--entrypoint','/bin/sleep',snap['image_id'],'infinity']).stdout.strip()
  state['container_id']=CID;save(state)
  run(['docker','start',CID])
  run(['docker','exec',CID,'mkdir','-p','/tests','/logs/verifier'])
  run(['docker','cp',str(task/'tests')+'/.',CID+':/tests'])
  # Original adapter stages pinned dependencies before the official timeout.
  verifier=NS(task=NS(paths=NS(task_dir=task)),environment=Environment(),verifier_env={},trial_paths=NS(verifier_dir=OUT))
  with verifier_network(verifier):
   await prepare_verifier(verifier)
   state.update(state='scoring',scoring_started_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()));save(state)
   started=time.monotonic()
   try:
    result=await verifier.environment.exec('bash /tests/test.sh > /logs/verifier/test-stdout.txt 2>&1',env=verifier.verifier_env,timeout_sec=7200)
    state['exit_code']=result.return_code
   except TimeoutError:
    state['timed_out']=True
   state['scoring_seconds']=time.monotonic()-started
  # Stop only the new scoring container before collecting its logs.
  run(['docker','stop','-t','2',CID])
  run(['docker','cp',CID+':/logs/verifier/.',str(OUT)])
  assert hashes=={str(p.relative_to(task)):sha(p) for p in (task/'tests').rglob('*') if p.is_file()}
  if state.get('timed_out'):
   state.update(state='verifier_timeout',reward=None)
  else:
   validate_test_report(verifier)
   reward=(OUT/'reward.txt').read_text().strip();assert reward in ('0','1')
   state.update(state='finished',reward=int(reward),summary=json.loads((OUT/'ctrf.json').read_text())['results']['summary'])
 except Exception as e:
  state.update(state='engineering_failure',error_type=type(e).__name__,error=str(e));(OUT/'exception.txt').write_text(traceback.format_exc())
 finally:
  if CID:
   subprocess.run(['docker','stop','-t','2',CID],capture_output=True)
   state['container_removed']=subprocess.run(['docker','rm',CID],capture_output=True).returncode==0
  state['finished_utc']=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime());save(state)
 print(json.dumps(state))
asyncio.run(main())
