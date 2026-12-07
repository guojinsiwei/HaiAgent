from pathlib import Path
import json,hashlib,shutil,math,collections,time
R=Path('/data/share/lizh639/zh-memory-ablation50-20261110');F=Path('/data/share/lizh639/frozen-baselines-20261109');P=Path('/data/share/lizh639/zhv2-efficiency-pilot-20261110')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n')
assert not R.exists();R.mkdir();shutil.copytree(P/'sources/current',R/'source',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
original={str(p.relative_to(R/'source')):sha(p) for p in (R/'source').rglob('*.py')}
config=R/'source/additive/config.py';text=config.read_text();needle='_ARM_FEATURES = deepcopy(ARMS)';assert text.count(needle)==1
text=text.replace(needle,needle+'\n# Explicit counterfactual configuration for the authorized memory-only ablation.\n_ARM_FEATURES["full_no_task_memory"] = _features("exploration", "local_memory", "workflow_evolution")');config.write_text(text)
import sys
sys.path.insert(0,str(R/'source'))
from additive.config import make_solver_seed_config,validate_config
from additive.manifest import freeze_tasks
from additive.evolution import Registry
from additive.graph import solver_seed_graph
m=json.loads((F/'splits/osworld_verified/manifest.json').read_text());eligible=[];excluded=[];instances=set();raws={}
for row in m['tasks']:
 if row['split']!='evolution':continue
 p=F/'splits/osworld_verified'/row['path'];assert sha(p)==row['sha256'];raw=json.loads(p.read_text());reason=None
 if any('googledrive' in step.get('type','').lower() for step in raw.get('config',[])):reason='official_setup_requires_unavailable_GoogleDrive_credentials'
 if row['id']=='69acbb55-d945-4927-a87b-8480e1a5bb7e':reason='documented_Scholar_network_initialization_dependency_unavailable'
 task={'task_id':row['id'],'instruction':raw['instruction'],'split':'train','environment_task':raw}
 instance=freeze_tasks([task])[0]['instance_sha256']
 if instance in instances:reason=reason or 'duplicate_official_environment_instance'
 instances.add(instance)
 if reason:excluded.append({'id':row['id'],'stratum':row['stratum'],'reason':reason,'task_sha256':row['sha256']});continue
 eligible.append(row);raws[row['id']]=task
assert len(eligible)>=50
buckets=collections.defaultdict(list)
for row in eligible:buckets[row['stratum']].append(row)
ideal={k:50*len(v)/len(eligible) for k,v in buckets.items()};quota={k:max(1,math.floor(v)) for k,v in ideal.items()}
while sum(quota.values())>50:
 k=max((k for k in quota if quota[k]>1),key=lambda k:quota[k]-ideal[k]);quota[k]-=1
while sum(quota.values())<50:
 k=max((k for k in quota if quota[k]<len(buckets[k])),key=lambda k:(ideal[k]-quota[k],k));quota[k]+=1
rows=[]
for k,items in buckets.items():rows.extend(sorted(items,key=lambda x:hashlib.sha256(('zh50-memory42:'+x['id']).encode()).hexdigest())[:quota[k]])
rows.sort(key=lambda x:hashlib.sha256(('zh50-order42:'+x['id']).encode()).hexdigest());tasks=[raws[x['id']] for x in rows];manifest=freeze_tasks(tasks)
assert len(tasks)==50
write(R/'tasks.json',tasks)
initial={}
for variant,arm in [('with_memory','full'),('without_memory','full_no_task_memory')]:
 cfg=make_solver_seed_config(arm);cfg.update(allow_live=True,limits={'max_steps':50,'max_requests':150,'max_seconds':7200},task_manifest=manifest,validation_tasks=[]);cfg=validate_config(cfg);assert cfg['graph']==solver_seed_graph()
 write(R/'configs'/(variant+'.json'),cfg);registry=Registry(R/'arms'/variant/'train/registry',cfg);v=registry.current();assert not v['task_experiences'] and not v['collaboration_experiences'] and not v['training_task_ids'];initial[variant]=v
assert initial['with_memory']==initial['without_memory']
old=Path('/data/share/lizh639/jz-live-validation-20261104/lite-osworld-solver-glm-20261107/maintenance/zh-v3/maintenance/expansion-150/prepared/full.json');assert json.loads(old.read_text())['graph']==initial['with_memory']['graph']
osdir=R/'os_environment';osdir.mkdir()
for p in (P/'os_environment').glob('*.py'):shutil.copyfile(p,osdir/p.name)
for n in ['OSWorld','vm']:(osdir/n).symlink_to((P/'os_environment'/n).resolve(),target_is_directory=True)
(osdir/'assets').mkdir()
write(R/'initial-version.json',initial['with_memory'])
write(R/'plan.json',{'at':time.time(),'benchmark':'OSWorld-Verified pinned 369','variants':['with_memory','without_memory'],'per_variant_tasks':50,'total_episodes':100,'repeats':1,'selection_seed':42,'selection':'proportional stratum allocation; SHA256 within-stratum and common order; setup-availability exclusions before selection; scores unused','strata':quota,'eligible_count':len(eligible),'eligibility_exclusions':excluded,'rows':rows,'initial_graph':initial['with_memory']['graph'],'initial_version_id':initial['with_memory']['version_id'],'initial_task_experiences':0,'initial_collaboration_experiences':0,'learning_every_valid_trajectories':4,'workflow_evolution_both':True,'task_memory_learning_and_retrieval':{'with_memory':True,'without_memory':False},'release_policy':'unchanged zh_real_fragment_trial_v4; paired same-input real model next-action replay; zero GUI; local_executable_trial; quality_gain_proven=false','per_variant_concurrency':4,'total_concurrency':8,'shared_capacity':{'OS':16,'independent_cold':4,'models':32,'model_start_interval_seconds':2},'limits':{'GUI_calls':50,'all_role_model_calls':150,'effective_seconds':7200},'budget':'original cumulative OS 1000 CNY SQLite, all charges and reserves retained','historical_graph_experiences_imported':False,'test75_percent_used':False,'engineering_failure_policy':'stop affected variant admission; paid siblings drain; no automatic replay; other variant continues','final_incomplete_batch':'keep last two valid trajectories; no forced extra learning'})
write(R/'PREPARATION.json',{'at':time.time(),'original_source_sha256':'0b02bf49f48374f2bc93d3de80ced29e32de1b84a24c29d4356d84d7988277e0','original_source_files':original,'only_algorithm_source_extension':'config.py adds explicit full_no_task_memory alias; original public ARMS matrix unchanged','configs':{v:sha(R/'configs'/(v+'.json')) for v in initial},'same_single_solver_empty_start':True,'old_initial_config':str(old),'old_initial_config_sha256':sha(old),'actual_model_calls':0,'actual_GUI_actions':0})
print(json.dumps({'root':str(R),'selected':len(tasks),'eligible':len(eligible),'excluded':len(excluded),'strata':quota,'first_four':[x['id'] for x in rows[:4]],'initial_graph':initial['with_memory']['graph']}))
