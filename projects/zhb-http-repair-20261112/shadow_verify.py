from pathlib import Path
import fcntl,hashlib,json,os,sys,time
r=Path(__file__).resolve().parent;w=r.parent;prod=w/'zh_pair_maintenance.py';meta=json.loads((r/'PATCH.json').read_text())
sys.path.insert(0,str(w));os.environ['PYTHONDONTWRITEBYTECODE']='1'
ns={'__name__':'zhb_http_shadow','__file__':str(prod)}
exec(compile((r/'zh_pair_maintenance.py').read_text(),str(prod),'exec'),ns)
lane=ns['lane_path']('B/osworld_verified');key='B/osworld_verified'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
with (w/'cycle.lock').open('a') as cycle, (w/'zh-pair-maintenance/patrol.lock').open('a') as patrol, (lane/'arms/without_memory/batch.lock').open('r') as batch:
 for f in [cycle,patrol,batch]:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 assert sha(prod)==meta['old_maintenance_sha256'],'production maintenance changed; rebuild required'
 assert sha(w/'maintenance_cycle.py')==meta['old_cycle_sha256'],'production cycle changed; rebuild required'
 ns['verify_registration'](key)
 assert ns['hold'](lane) is None
 actual=ns['process_snapshot']()[key];assert not actual['coordinators'] and not actual['workers'],actual
 before=(lane/'progress.json').read_bytes();progress,retained=ns['prepare'](lane,allow_cleanup=False)
 assert (lane/'progress.json').read_bytes()==before,'readonly preflight changed checkpoint'
 assert progress['valid']==27 and progress['successes']==19
 assert progress['blocked'] is None and len(progress['pending_learning'])==3
 assert len(retained)==1 and retained[0]['task']=='bf4e9888-f10f-47af-8dba-76413038b73c'
 assert retained[0]['reserved_calls']==1 and abs(retained[0]['reserved_cny']-1.1670016)<1e-9
 protected={str(p):sha(p) for p in [lane/'progress.json',lane/'arms/without_memory/train/registry/registry.json',lane/'cases/evolution/bf4e9888-f10f-47af-8dba-76413038b73c/episode/result.json',lane/'cases/evolution/bf4e9888-f10f-47af-8dba-76413038b73c/episode/cost-ledger.jsonl',lane/'cases/evolution/bf4e9888-f10f-47af-8dba-76413038b73c/episode/transport-events.jsonl',lane/'configs/without_memory.json',lane/'tasks.json']}
 data={'at':time.time(),'status':'passed_readonly','lane':str(lane),'checkpoint_sha256':sha(lane/'progress.json'),'retained':retained,'pending_learning':progress['pending_learning'],'valid':27,'successes':19,'active_version_id':progress['version_id'],'protected_hashes':protected,'live_before':actual,'new_model_calls':0,'new_GUI_actions':0}
 (r/'SHADOW-VERIFY.json').write_text(json.dumps(data,indent=2)+'\n');print(json.dumps(data))
