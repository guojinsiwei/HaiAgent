import hashlib,json,shutil,subprocess,time
from pathlib import Path
ROOT=Path('/data/share/lizh639/aflow-gui-live-20261110')
SOURCE=Path('/home/lizh639/aflow_gui_reproduction_20261109_232919_ec8788')
FIXED=Path('/data/share/lizh639/frozen-baselines-20261109')
def write(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert not ROOT.exists(),'Existing live root: inspect before changing or resuming'
ROOT.mkdir();(ROOT/'source').mkdir()
for folder in ['common','adapters','tests','configs']:
 shutil.copytree(SOURCE/folder,ROOT/'source'/folder,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
for name in ['upstream-lock.json','requirements.lock','mechanism-checklist.csv']:shutil.copyfile(SOURCE/name,ROOT/'source'/name)
assert json.loads((SOURCE/'upstream-lock.json').read_text())['commit']=='3f457218fc716093fe53f6df8a5d5e6379d66346'
checks={}
for p in (ROOT/'source').rglob('*'):
 if p.is_file():
  rel=p.relative_to(ROOT/'source');assert sha(p)==sha(SOURCE/rel),str(rel);checks[str(rel)]=sha(p)
osdir=ROOT/'os_environment';osdir.mkdir()
for p in (FIXED/'os_environment').glob('*.py'):shutil.copyfile(p,osdir/p.name)
for name in ['OSWorld','vm']:(osdir/name).symlink_to((FIXED/'os_environment'/name).resolve(),target_is_directory=True)
(osdir/'assets').mkdir();(ROOT/'offline').mkdir()
image=subprocess.check_output(['docker','image','inspect','docker.m.daocloud.io/library/python:3.11-slim-bookworm','--format','{{.Id}}'],text=True).strip()
assert image=='sha256:f06d01d4ba3f8ad5af45a3ec87df19c1d317d8e8961edc0fabda61811af6f7cf'
splits={}
for bench in ['osworld_verified','webarena_verified']:
 p=FIXED/'splits'/bench/'manifest.json';v=json.loads(p.read_text());splits[bench]={'manifest_sha256':sha(p),'counts':v['counts'],'evolution_repeats':3,'test_repeats':1}
 write(ROOT/'plans'/(bench+'.json'),{'benchmark':bench,'tasks':v['tasks'],'source_manifest_sha256':sha(p),'order_rule':'sha256(common-evolution-42:benchmark:task_id), repeat-major','initial_architectures':1,'new_candidates_max':20,'optimization_repeats':3,'test_repeats':1})
write(ROOT/'config.json',{'at':time.time(),'method':'AFlow / Meta Agent Search GUI adaptation','upstream_commit':'3f457218fc716093fe53f6df8a5d5e6379d66346',
 'model':'glm-5.3-flash','reasoning_effort':'low','splits':splits,'new_candidates':20,'initial_designs':1,'debug_total_attempts':3,
 'separate_selection':False,'final_version':'last_valid_evaluated_candidate','test_feedback_used':False,'optimization_concurrency_per_benchmark':4,
 'os_task_capacity_shared':16,'web_task_capacity_shared':20,'independent_cold':{'os':4,'web':4},'model_seats':32,'model_start_interval_seconds':2,
 'limits':{'os_gui_actions':50,'web_gui_actions':30,'all_role_calls_per_episode':150,'effective_seconds_per_episode':7200},
 'budget':'Existing cumulative per-benchmark 1000 CNY SQLite ledgers; all old charges and reservations retained; no increases',
 'sandbox_image':image,'sandbox_python':'3.11 in isolated minimal image; parent Python3.12','synthetic':False})
write(ROOT/'ORIGINAL-SOURCE-VERIFY.json',{'at':time.time(),'source':str(SOURCE),'files':checks,'original_files_unchanged':True,'live_adapter_separate':True})
print(json.dumps({'root':str(ROOT),'files_verified':len(checks),'sandbox_image':image,'splits':splits,'model_calls':0}))

(ROOT/'source/upstream').symlink_to(SOURCE/'upstream',target_is_directory=True)
