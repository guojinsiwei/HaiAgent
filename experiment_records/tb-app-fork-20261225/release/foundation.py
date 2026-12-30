"""Create the common restart and run the three-arm offline gate before any POST."""
import os,sys,hashlib,json,time,collections,concurrent.futures as cf,traceback,uuid,fcntl,math
from pathlib import Path
import host, fork_gate as gate, bank,tb_points,app_points
from settings200 import CFG,TEMPS,ARMS,METHOD,AUX,CAP,FINGERPRINT,RATES
from infra_tb import ROOT,read,save,serial,sha,now,log,redact
from fork_gate import require

B=Path(__file__).resolve().parent
def lock():
 os.umask(0o077)
 handles=[]
 for p in [B,ROOT,ROOT/'gym-fork20-20261225']:
  handle=(p/'campaign.lock').open('a');fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB);handles.append(handle)
 require(B==Path.cwd()==ROOT/'tb-app-fork-20261225' and not gate.held(),'scope/hold')
 return handles
def restart():
 tb=tb_points.build();ap=app_points.build()
 pts=[p for pair in zip(tb,ap) for p in pair]
 require(len(tb)==len(ap)==5 and len({p['task']for p in pts})==10 and all(p['source']['score']==0 and p['records'] for p in pts),'invalid cohort')
 return json.loads(serial(pts))
def build(pts):
 mem,evidence=bank.build(pts)
 plan=dict(experiment=B.name,benchmark='tb21-appworld',cfg=CFG,temperature=TEMPS,arms=list(ARMS),methods=METHOD,auxiliary_temperature=AUX,
  samples=1,turns=CAP,maxRequests=400,maxTools=600,seconds=7200,workers=8,api_slots=4,max_tokens=16384,thinking='disabled',
  fingerprint=FINGERPRINT,v4=host.V4,dsh='0.2.0-rc.2',memory={p['task']:evidence[p['task']] for p in pts},
  cap=None,batch_ceiling_cny=None,repeats=5,points=pts,price_cny=RATES,route='offline-peer-8.invalid',endpoint='https://api.deepseek.com/v1/chat/completions',
  files={f.name:sha(f.read_bytes()) for f in sorted(B.iterdir()) if f.suffix in ('.py','.mjs','.yml')})
 jobs=[]
 for n in range(5):
  for j,p in enumerate(pts):
   for k in range(3):jobs.append([p['id'],n,ARMS[(n+j+k)%3]])
 plan['jobs']=jobs
 return dict(plan,id=sha(serial(plan))),mem
def job(plan,p,arm,n,attempt,phase):
 v=dict(task=p['task'],benchmark=p['benchmark'],workspace='/app',wall=7200,source=host.V4 if arm=='delta_v4' else None,
     point=p['id'],arm=arm,repeat=n,phase=phase,attempt=attempt,cfg=CFG,experiment=plan['id'])
 return dict(v,id=sha(serial(v)))
def offline(plan,mem,pts,out):
 def test(p,a):
  task=p['task'];d=out/task/a
  j=job(plan,p,a,0,0,'smoke')
  try:
   summary=host.run(d,p,j,mem[task] if a=='rb' else None)
   require(not (d/'physical.jsonl').exists() and read(d/'meter.json')['physical']==0,'not offline')
   tag=p['id']+'/'+a
   v=sha(serial(gate.validation_inputs[task,a]))
   save(d/'check.json',dict(input=v,tag=tag,seen=summary['observations'],prior=summary['score'],at=now()))
   print('ok',task,a,flush=True)
   return tag,v,summary['observations']
  except Exception as e:
   save(d/'failure.json',dict(error=redact(e),stack=[[Path(x.filename).name,x.lineno] for x in traceback.extract_tb(e.__traceback__)]))
   print('error',task,a,redact(e),flush=True)
   return None
 with cf.ThreadPoolExecutor(6) as ex:
  jobs=[ex.submit(test,p,a) for p in pts for a in ARMS]
  result=[f.result() for f in jobs]
 require(all(result),'offline check error')
 inputs={k:v for k,v,o in result};obs={k.split('/')[0]:o for k,v,o in result}
 require(len(obs)==len(pts) and len(inputs)==3*len(pts) and all(obs[k.split('/')[0]]==o for k,v,o in result),'state mismatch')
 return dict(plan=plan['id'],inputs=inputs,observations=obs,at=now(),folder=str(out),offline=True)
