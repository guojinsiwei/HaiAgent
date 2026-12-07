from pathlib import Path
import json,hashlib,zipfile,shutil,time
R=Path('/data/share/lizh639/zhv2-efficiency-pilot-20261110');F=Path('/data/share/lizh639/frozen-baselines-20261109')
OLD=Path('/data/share/lizh639/jz-live-validation-20261104/lite-osworld-solver-glm-20261107/maintenance/zh-v3')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n')
assert not R.exists();R.mkdir()
zip_path=R.with_name(R.name+'-input.zip');assert sha(zip_path)=='97103a3d07dd80a44a14318d518de5adb29be2bca99d07ac32a88285b09577a3'
z=zipfile.ZipFile(zip_path);assert all((R/'incoming'/x.filename).resolve().is_relative_to((R/'incoming').resolve()) for x in z.infolist());z.extractall(R/'incoming')
for variant in ['current','zhv2']:
 d=R/'sources'/variant;d.mkdir(parents=True)
 source=OLD/'maintenance/fragment-release-v4/runtime' if variant=='current' else R/'incoming/ZHv2'
 for folder in ['additive','yz_source']:shutil.copytree(source/folder,d/folder,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
lock=json.loads((R/'incoming/ZHv2/source-lock.json').read_text())
for rel,h in lock['source_files'].items():assert sha(R/'incoming/ZHv2'/rel)==h,rel
original=json.loads((R/'incoming/ZHv2/provenance/source-lock.ZH-original.json').read_text())
for rel,h in original['source_files'].items():
 p=R/'sources/current'/rel
 if p.exists():assert sha(p)==h,rel
registry=OLD/'maintenance/expansion-150/arms/full/train/registry/registry.json';state=json.loads(registry.read_text());version=state['versions'][state['active_version_id']]
cfg=json.loads((OLD/'maintenance/expansion-150/prepared/full.json').read_text());cfg.update(allow_live=True,limits={'max_steps':50,'max_requests':150,'max_seconds':7200},task_manifest=[],validation_tasks=[])
write(R/'agent-config.json',cfg);write(R/'version.json',version)
history=state['training_trajectories'];ids=sorted(k for k,v in history.items() if v.get('completed') and len(v.get('transitions',[]))>=6)[:4];assert len(ids)==4
write(R/'learning-trajectories.json',[history[k] for k in ids])
selected=['2ad9387a-65d8-4e33-ad5b-7580065a27ca','af630914-714e-4a24-a7bb-f9af687d3b91','3ce045a0-877b-42aa-8d2c-b4a863336ab8','3ef2b351-8a84-4ff2-8724-d86eae9b842e','1e8df695-bd1b-45b3-b557-e7d599cf7597','72f83cdc-bf76-4531-9a1b-eb893a13f8aa']
manifest=json.loads((F/'splits/osworld_verified/manifest.json').read_text());rows=[next(x for x in manifest['tasks'] if x['id']==i and x['split']=='evolution') for i in selected]
for row in rows:assert sha(F/'splits/osworld_verified'/row['path'])==row['sha256']
write(R/'plan.json',{'at':time.time(),'tasks':rows,'variants':['current','zhv2'],'episodes':12,'repeats':1,'concurrency_total':4,'per_variant':2,'learning_compare':'same four historical trajectories; first native learning request per lane; four real calls; no publishing','task_selection':'six dependency-light evolution-side tasks covering chrome/os/writer/calc/gimp; convenience pilot, no significance claim','limits':cfg['limits'],'original_registry_sha256':sha(registry),'original_registry':str(registry),'frozen_version':version['version_id'],'history_ids':ids,'shared_budget':'existing OS cumulative 1000 CNY; no reset or increase','historical_exposure':True})
osdir=R/'os_environment';osdir.mkdir()
for p in (F/'os_environment').glob('*.py'):shutil.copyfile(p,osdir/p.name)
for n in ['OSWorld','vm']:(osdir/n).symlink_to((F/'os_environment'/n).resolve(),target_is_directory=True)
(osdir/'assets').mkdir()
write(R/'preparation.json',{'at':time.time(),'zip_sha256':sha(zip_path),'current_agent_sha256':sha(R/'sources/current/additive/agent.py'),'optimized_agent_sha256':sha(R/'sources/zhv2/additive/agent.py'),'frozen_version':version['version_id'],'task_experiences':len(version['task_experiences']),'collaboration_experiences':len(version['collaboration_experiences']),'historical_learning_tasks':ids,'real_model_calls':0,'originals_unchanged':True})
print(json.dumps({'root':str(R),'tasks':len(rows),'version':version['version_id'],'learning_ids':ids}))
