"""Audited phase extension: immutable old results, inherited registry, new heldout."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path


def read(path): return json.loads(Path(path).read_text())


def write(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(value, indent=2)); temp.replace(path)


def validate_extension(old_tasks, new_tasks, new_train_count, new_heldout_count):
    from additive.manifest import freeze_tasks
    old_ids = {x['task_id'] for x in old_tasks}
    assert len(old_ids) == len(old_tasks)
    assert not old_ids.intersection(x['task_id'] for x in new_tasks), 'old task reused'
    assert sum(t['split']=='train' for t in new_tasks)==new_train_count
    assert sum(t['split']=='heldout' for t in new_tasks)==new_heldout_count
    freeze_tasks([*old_tasks, *new_tasks])
    # Original heldout tasks stay permanently excluded from later training.
    train_ids={t['task_id'] for t in new_tasks if t['split']=='train'}
    assert not train_ids.intersection(t['task_id'] for t in old_tasks if t['split']!='train')


def seed_arm(old_root, new_root, arm, old_config, new_config, all_tasks, learning_every):
    from additive.config import validate_config
    from additive.evolution import Registry
    old_root,new_root=Path(old_root),Path(new_root)
    old=old_root/'arms'/arm; target=new_root/'arms'/arm
    assert not (target/'train').exists(), 'continuation already seeded'
    before=read(old/'train/registry/registry.json')
    report=read(old/'train/status.json'); held=read(old/'heldout/results.json')
    assert report['status']=='completed' and len(report['results'])==48
    assert len(held)==32 and all(r['status']!='paused' for r in held)
    assert report['learning_every']==learning_every
    assert not any(row['status']=='paused' for row in report['results'])
    assert {k:v for k,v in old_config.items() if k!='task_manifest'} == {k:v for k,v in new_config.items() if k!='task_manifest'}, 'mechanism configuration changed'
    cfg=validate_config(new_config)
    tasks=[t for t in all_tasks if t['split']=='train']
    old_tasks=read(old/'train/tasks.json')
    assert tasks[:48]==old_tasks
    train=target/'train'; train.mkdir(parents=True)
    # Read-only symlinks make old evidence available to history retrieval and
    # fragment reconstruction. No previous episode is executed again.
    hashes={}
    for i,row in enumerate(report['results'],1):
        case=old/'train'/('task-%04d'%i)
        p=case/'episode/result.json'
        if not p.exists():p=case/'provisioning-result.json'
        original=read(p)
        assert all(original.get(k)==v for k,v in row.items() if k not in ('skip_kind','runtime_source'))
        assert row['task_id']==old_tasks[i-1]['task_id']
        hashes[str(p)]=hashlib.sha256(p.read_bytes()).hexdigest()
        (train/case.name).symlink_to(case,target_is_directory=True)
    registry=Registry(train/'registry',cfg)
    initial=registry._read(); state=deepcopy(before)
    state['config_identity']=initial['config_identity']; state['identity']=initial['identity']
    state['history'].append({'event':'authorized_cohort_extension','prior_registry':str(old/'train/registry/registry.json'),
                             'old_config_identity':before['config_identity'],'prior_heldout_excluded':True})
    registry._write(state)
    assert registry.current()==before['versions'][before['active_version_id']]
    assert registry._read()['versions']==before['versions']
    assert registry._read()['training_trajectories']==before['training_trajectories']
    report=deepcopy(report);report['status']='running'
    report['task_manifest_sha256']=hashlib.sha256(json.dumps(tasks,sort_keys=True).encode()).hexdigest()
    write(train/'status.json',report);write(train/'tasks.json',tasks);write(train/'config.json',cfg)
    write(target/'phase1-heldout.json',held)
    receipt={'prior_root':str(old_root),'inherited_version_id':before['active_version_id'],
             'retained_training_rows':48,'retained_early_heldout_rows':32,
             'original_result_sha256':hashes,'new_training_rows':len(tasks)-48,
             'new_heldout_rows':sum(t['split']=='heldout' for t in all_tasks),
             'old_results_replayed':False,'old_heldout_used_for_learning':False}
    write(target/'continuation-seed.json',receipt)
    return receipt


def install_resume():
    import additive.experiment as experiment
    original=experiment.reusable_result
    def reuse(manifest,case,task,config,version):
        case=Path(case);p=case/'episode/result.json'
        if not p.exists():p=case/'provisioning-result.json'
        if p.exists():
            job=read(case/'execution.json');result=read(p)
            assert job['task']==task and job['config']==config
            assert job['version']==version or result['status']=='engineering_failure'
            assert result['status']!='paused','interrupted task needs reconciliation'
            return dict(result,runtime_source=job['source_sha256'])
        return original(manifest,case,task,config,version)
    experiment.reusable_result=reuse
