from pathlib import Path
import hashlib,json,time,shutil,py_compile,sys
R=Path('/data/share/lizh639/aflow-gui-live-20261110');F=Path('/data/share/lizh639/frozen-baselines-20261109')
sys.path.insert(0,str(R))
from live_runtime import read,write
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
assert not (R/'launch.json').exists()
assert 'Ran 23 tests' in (R/'offline/original-tests.log').read_text() and '\nOK\n' in (R/'offline/original-tests.log').read_text()
checks={'original_23_tests_peer_locked_environment':True,**read(R/'VERIFY-sandbox.json')['checks']}
for b in ['osworld_verified','webarena_verified']:
 v=read(R/'preflight'/b/'preflight.json');assert v['passed'] and v['model_requests']==0 and v['sandbox_removed'];checks[b+'_native_gui_official_score']=True
for p,h in read(R/'ORIGINAL-SOURCE-VERIFY.json')['files'].items():assert sha(R/'source'/p)==h
checks['original_peer_source_unchanged']=True
cfg=read(R/'config.json');cfg.update(method='AFlow GUI adaptation',initial_designs=1,parent_top_k=4,parent_policy='unmodified pinned DataUtils: score*100, alpha .2, lambda .3',new_candidates=20,proposal_attempts=3,convergence_early_stop=False,selection='last_valid_evaluated_candidate',original_tests_python='/home/lizh639/aflow_gui_reproduction_20261109_232919_ec8788/.venv/bin/python',production_python='/data/share/lizh639/suz-osworld20-20261023/.venv/bin/python',kernel_isolation='minimal read-only no-network nonroot runc container; original Landlock source retained')
write(R/'config.json',cfg)
release=R/'releases/v1';release.mkdir(parents=True,exist_ok=False)
for n in ['live_runtime.py','aflow_live.py']:shutil.copyfile(R/n,release/n);py_compile.compile(str(release/n),doraise=True)
files={}
for folder in ['source/common','source/adapters','source/configs','releases/v1','os_environment','plans']:
 for p in (R/folder).rglob('*'):
  if p.is_file() and p.suffix in ['.py','.json'] and not any(x in p.parts for x in ['__pycache__','OSWorld','vm','assets']):files[str(p.relative_to(R))]=sha(p)
for n in ['config.json','runtime-worker.py','source/upstream-lock.json','source/requirements.lock','dependency-gates.json']:files[n]=sha(R/n)
up=read(R/'source/upstream-lock.json')
external={str(R/'source/upstream/AFlow'/n):h for n,h in up['files'].items()}
external.update(read('/data/share/lizh639/adas-gui-live-20261109/source-lock.json')['external_files'])
write(R/'source-lock.json',{'at':time.time(),'release':'v1','files':files,'external_files':external,'peer_source_unchanged':True})
write(R/'preflight.json',{'at':time.time(),'passed':all(checks.values()),'checks':checks,'real_model_calls':0,'diagnostic_GUI_actions':2})
write(R/'DEPLOYMENT.json',{'at':time.time(),'state':'ready_for_authorized_launch','entry':str(release/'aflow_live.py'),'protocol':cfg,'preflight':read(R/'preflight.json'),'peer_source':'/home/lizh639/aflow_gui_reproduction_20261109_232919_ec8788','gated_dependencies':read(R/'dependency-gates.json')})
print(json.dumps({'state':'ready','checks':checks,'files':len(files),'external_files':len(external)}))
