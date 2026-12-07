"""Regrade the frozen FEAL submission without invoking a solver."""
from pathlib import Path
import base64, json, subprocess, sys

REMOTE = r'''
from pathlib import Path
from types import SimpleNamespace as NS
import asyncio,hashlib,json,subprocess,sys,time,traceback
ROOT=Path('/mnt/sdb/home/lizh639/tb2-hld-v8-recovery5-20261201')
OUT=ROOT/'maintenance/feal-regrade-20261202'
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
 row=next(r for r in json.loads((ROOT/'health.json').read_text())['rows'] if r['task']=='feal-differential-cryptanalysis')
 trial=Path(row['result']['trial']);snap=json.loads((trial/'submission-snapshot.json').read_text())
 assert snap['before_verifier'] and snap['attempt_id']==row['attempt_id']
 image=json.loads(run(['docker','image','inspect',snap['image_id']]).stdout)[0]
 assert image['Id']==snap['image_id']
 task=ROOT/'dependencies/official/tasks/feal-differential-cryptanalysis'
 def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
 hashes={str(p.relative_to(task)):sha(p) for p in (task/'tests').rglob('*') if p.is_file()}
 state={'state':'preparing','original_trial':str(trial),'image_id':snap['image_id'],'attempt_id':row['attempt_id'],
        'model_calls':0,'timeout_seconds':1800,'cpus':1,'memory_bytes':2147483648,'test_hashes':hashes,
        'started_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())}
 save(state)
 CID=None
 try:
  CID=run(['docker','create','--name','hld-v8-feal-regrade-20261202','--cpus','1','--memory','2g',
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
    result=await verifier.environment.exec('bash /tests/test.sh > /logs/verifier/test-stdout.txt 2>&1',env=verifier.verifier_env,timeout_sec=1800)
    state['exit_code']=result.return_code
   except TimeoutError:
    state['timed_out']=True
   state['scoring_seconds']=time.monotonic()-started
  # Stop only the new scoring container so timed-out attack children exit.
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
'''

root = '/mnt/sdb/home/lizh639/tb2-hld-v8-recovery5-20261201'
out = root + '/maintenance/feal-regrade-20261202'
extended = '--extended' in sys.argv
if extended:
    REMOTE = REMOTE.replace('feal-regrade-20261202', 'feal-regrade-20261202-7200')
    REMOTE = REMOTE.replace('timeout_sec=1800', 'timeout_sec=7200')
    REMOTE = REMOTE.replace("'timeout_seconds':1800", "'timeout_seconds':7200,'original_timeout_seconds':1800,'extended_timeout_diagnostic':True")
    out += '-7200'
if '--launch' in sys.argv:
    code = """from pathlib import Path
import subprocess,json,time
if EXTENDED:
 old=Path(ROOT)/'maintenance/feal-regrade-20261202'
 status=json.loads((old/'status.json').read_text())
 assert status.get('reward') is None, 'Original regrade already has a score; preserve it'
 if status['state'] in ('scoring','preparing'):
  cid=status['container_id']
  d=json.loads(subprocess.run(['docker','inspect',cid],check=True,capture_output=True,text=True).stdout)[0]
  assert d['Id']==cid and d['Name']=='/hld-v8-feal-regrade-20261202' and d['Image']==status['image_id']
  (old/'superseded.json').write_text(json.dumps({'reason':'User increased grading timeout to 7200 seconds','replacement':OUT,'container_id':cid,'model_calls':0},indent=2))
  subprocess.run(['docker','stop','-t','2',cid],check=True,capture_output=True,text=True)
  deadline=time.monotonic()+60
  while time.monotonic()<deadline:
   status=json.loads((old/'status.json').read_text())
   if status.get('container_removed'):break
   time.sleep(1)
  assert status.get('container_removed'), 'Previous scoring container cleanup not confirmed'
root=Path(ROOT);out=Path(OUT);out.mkdir(parents=True)
(out/'worker.py').write_text(SOURCE)
with (out/'worker.log').open('w') as log:
 p=subprocess.Popen([str(root/'venv/bin/python'),str(out/'worker.py')],cwd=root,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
print(json.dumps({'launched':True,'pid':p.pid,'receipt':str(out/'status.json')}))
"""
    code = 'EXTENDED='+repr(extended)+'\nROOT='+repr(root)+'\nOUT='+repr(out)+'\nSOURCE='+repr(REMOTE)+'\n'+code
else:
    code = """from pathlib import Path
import json,subprocess
p=Path(OUT);s=p/'status.json'
print(s.read_text() if s.exists() else '{"state":"not_started"}')
t=p/'test-stdout.txt'
if t.exists():print('TEST_TAIL',t.read_text(errors='replace')[-4000:])
elif s.exists():
 d=json.loads(s.read_text());cid=d.get('container_id')
 if cid:
  r=subprocess.run(['docker','exec',cid,'tail','-c','2500','/logs/verifier/test-stdout.txt'],capture_output=True,text=True,timeout=15)
  print('LIVE_TEST_TAIL',r.stdout)
"""
    code = 'OUT='+repr(out)+'\n'+code
cmd = "python3 -c \"import base64;exec(base64.b64decode('"+base64.b64encode(code.encode()).decode()+"'))\""
r = subprocess.run(['ssh','-T','-o','BatchMode=yes','-i','C:/Users/54177/.ssh/cubestudio_notebook',
                    'lizh639@172.16.108.236',cmd],capture_output=True,text=True,timeout=90)
print(r.stdout);print(r.stderr[-2000:]);r.check_returncode()
if '--launch' not in sys.argv:
    p=Path(__file__).resolve().parents[1]/'verification/v8-recovery5-20261201/feal-regrade.txt'
    p.write_text(r.stdout,encoding='utf-8')
