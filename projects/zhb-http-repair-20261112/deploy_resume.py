from pathlib import Path
import fcntl,hashlib,json,os,stat,subprocess,sys,time
r=Path(__file__).resolve().parent;w=r.parent;meta=json.loads((r/'PATCH.json').read_text());shadow=json.loads((r/'SHADOW-VERIFY.json').read_text())
prod=w/'zh_pair_maintenance.py';cyclepath=w/'maintenance_cycle.py';key='B/osworld_verified'
sys.path.insert(0,str(w));ns={'__name__':'zhb_http_deploy_check','__file__':str(prod)};exec(compile(prod.read_text(),str(prod),'exec'),ns)
lane=ns['lane_path'](key)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n')
with (w/'cycle.lock').open('a') as cycle,(w/'zh-pair-maintenance/patrol.lock').open('a') as patrol,(lane/'arms/without_memory/batch.lock').open('r') as owner:
 for f in [cycle,patrol,owner]:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 assert sha(prod)==meta['old_maintenance_sha256']
 assert sha(cyclepath)==meta['old_cycle_sha256']
 for p,digest in shadow['protected_hashes'].items():assert sha(Path(p))==digest,('checkpoint changed',p)
 assert sha(r/'zh_pair_maintenance.py')==meta['new_maintenance_sha256']
 assert sha(r/'maintenance_cycle.py')==meta['new_cycle_sha256']
 ns['verify_registration'](key);assert ns['hold'](lane) is None
 snap=ns['process_snapshot']()[key];assert not snap['coordinators'] and not snap['workers'],snap
 for name in ['zh_pair_maintenance.py','maintenance_cycle.py']:
  old=w/name;backup=r/(name+'.before');assert not backup.exists(),'deployment already attempted'
  backup.write_bytes(old.read_bytes());temp=w/('.'+name+'.zhb-http-'+str(os.getpid())+'.tmp');temp.write_bytes((r/name).read_bytes());os.chmod(temp,stat.S_IMODE(old.stat().st_mode));os.replace(temp,old)
 assert sha(prod)==meta['new_maintenance_sha256'] and sha(cyclepath)==meta['new_cycle_sha256']
 write(r/'DEPLOYMENT.json',{'at':time.time(),'status':'deployed','lane':str(lane),'patch':meta,'source_and_graph_release_unchanged':True,'checkpoint_preserved_before_native_resume':True,'reserved_call_retained':shadow['retained'],'no_paid_worker_signals':True})
 py=Path('/data/share/lizh639/suz-osworld20-20261023/.venv/bin/python');loader=Path('/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py')
 env=dict(os.environ,ZH_PAIR_ARM_ROOT=str(lane.parent),PYTHONDONTWRITEBYTECODE='1',CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void')
 with (w/'zh-pair-maintenance/B-osworld_verified.log').open('ab') as log:
  p=subprocess.Popen([str(py),str(loader),str(py),'-B','-u',str(prod),'--resume-lane',key],cwd=lane.parent.parent,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
 write(r/'RESUME-LAUNCH.json',{'at':time.time(),'pid':p.pid,'lane':str(lane),'protocol':'original native batch lock and registered checkpoint; no task replay'})
 print(json.dumps({'status':'deployed_and_native_resume_launched','pid':p.pid,'lane':str(lane)}))
