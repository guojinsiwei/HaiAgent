from pathlib import Path
import json,hashlib,shutil,sys,time
ROOT=Path('/data/share/lizh639/zh-no-memory-batch-20261110')
P=Path('/data/share/lizh639/zh-memory-ablation50-20261110');F=P.parent/'frozen-baselines-20261109'
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n')
assert not ROOT.exists(),'Existing root must not be overwritten'
ROOT.mkdir();shutil.copytree(P/'source',ROOT/'source',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
shutil.copytree(P/'os_environment',ROOT/'os_environment',symlinks=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc','assets'))
sys.path.insert(0,str(ROOT/'source'))
from additive.manifest import task_record
from additive.config import validate_config
from additive.evolution import Registry
from additive.graph import solver_seed_graph
receipts={}
for bench in ('osworld_verified','webarena_verified'):
 R=ROOT/bench;R.mkdir();(R/'source').symlink_to(ROOT/'source',target_is_directory=True);(R/'os_environment').symlink_to(ROOT/'os_environment',target_is_directory=True)
 manifest=read(F/'splits'/bench/'manifest.json');tasks=[];rows=[];duplicates=[];seen={}
 for row in manifest['tasks']:
  p=F/'splits'/bench/row['path'];assert sha(p)==row['sha256'];raw=read(p)
  t={'task_id':row['id'],'instruction':raw.get('instruction',raw.get('intent')),'split':'train' if row['split']=='evolution' else 'heldout','environment_task':raw}
  assert isinstance(t['instruction'],str) and t['instruction'];record=task_record(t)
  if record['instance_sha256'] in seen:duplicates.append({'task':row['id'],'duplicate_of':seen[record['instance_sha256']]})
  seen[record['instance_sha256']]=row['id'];tasks.append(t);rows.append(row)
 cfg=read(P/'configs/without_memory.json');cfg['limits']['max_steps']=50 if bench=='osworld_verified' else 30;cfg['task_manifest']=[task_record(t) for t in tasks];cfg=validate_config(cfg)
 assert not cfg['features']['task_memory'] and cfg['graph']==solver_seed_graph()
 write(R/'configs/without_memory.json',cfg);write(R/'tasks.json',tasks);write(R/'plan.json',{'benchmark':bench,'rows':rows,'tasks':tasks,'counts':manifest['counts'],'manifest_sha256':sha(F/'splits'/bench/'manifest.json')})
 reg=Registry(R/'arms/without_memory/train/registry',cfg);v=reg.current();assert not v['training_task_ids'] and not v['task_experiences']
 write(R/'initial-version.json',v)
 receipts[bench]={'counts':manifest['counts'],'duplicates':duplicates,'initial_version':v['version_id'],'config_sha256':sha(R/'configs/without_memory.json')}
# Keep the original algorithm and adapter isolated; edits are infrastructure routing.
text=(P/'entry.py').read_text();old="R=Path('/data/share/lizh639/zh-memory-ablation50-20261110')"
assert old in text;text=text.replace(old,"R=Path(os.environ['ZH_BATCH_ROOT']);BENCH=R.name")
text=text.replace("fixed().model_config('osworld_verified'","fixed().model_config(BENCH")
text=text.replace("'zh-memory50-20261110/'","'zh-no-memory-batch-20261110/'+BENCH+'/'")
text=text.replace("identity=read(jobfile)['task']['task_id'] if jobfile.exists() else", "identity=read(jobfile)['task']['task_id'] if jobfile.exists() else")
text=text.replace("root=R/'arms'/self.variant/", "root=R/'arms'/self.variant/")
(ROOT/'native_base.py').write_text(text)
write(ROOT/'source-lock.json',{'files':{str(p.relative_to(ROOT)):sha(p) for p in (ROOT/'source').rglob('*.py')},'pilot_entry_sha256':sha(P/'entry.py'),'pilot_source_lock_sha256':sha(P/'source-lock.json')})
write(ROOT/'PREPARE.json',{'at':time.time(),'benchmarks':receipts,'model_calls':0,'GUI_actions':0,'protocol':'Independent initial graph, evolution-only learning every 4 valid trajectories, final frozen heldout; no cross-task task memory; original limits and ledgers.'})
print(json.dumps(receipts))
