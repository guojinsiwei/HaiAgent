"""Write six offline configs and a source-pinned plan; no experiments are launched."""
import argparse
import hashlib
import json
from pathlib import Path

from .config import ARMS,make_config,validate_config
from .manifest import freeze_tasks


def prepare(directory,model,*,tasks=None,limits=None,design='legacy_additive_v1'):
    out=Path(directory)
    if out.exists():raise FileExistsError('preparation requires a new directory')
    if tasks is None:tasks=[]
    if not isinstance(tasks,list):raise ValueError('task manifest must be a list')
    for task in tasks:
        if (not isinstance(task,dict) or not isinstance(task.get('task_id'),str)
                or not task['task_id'].strip() or not isinstance(task.get('instruction'),str)
                or not task['instruction'].strip()):
            raise ValueError('every task requires a nonempty task_id and instruction')
    ids=[t['task_id'] for t in tasks]
    if len(set(ids))!=len(ids) or any(t.get('split') not in ('train','development','validation','heldout') for t in tasks):
        raise ValueError('unique task IDs and disjoint explicit splits required')
    cfgs={a:make_config(a,model=model,design=design) for a in ARMS}
    manifest = freeze_tasks(tasks)
    checks=[{'task_id':t['task_id'],'split':t['split']} for t in tasks if t['split'] in ('development','validation')]
    for cfg in cfgs.values():
        cfg['validation_tasks']=checks
        cfg['task_manifest']=manifest
        if limits is not None:
            cfg['limits']=dict(limits)
        validate_config(cfg)
    source=Path(__file__).resolve().parent
    files={'additive/'+p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(source.glob('*.py'))}
    # Pin transitive local transport/billing dependencies too. They are never
    # imported during preparation and contain no experiment credentials.
    for path in sorted((source.parent/'yz_source/python').rglob('*.py')):
        files[path.relative_to(source.parent).as_posix()]=hashlib.sha256(path.read_bytes()).hexdigest()
    plan={'schema_version':1,'status':'prepared_not_started','allow_live':False,'gpu':False,
          'arms':list(ARMS),'model':model,'learning_every':8,'shared_budget':None,
          'tasks':tasks,'source_files':files,
          'source_sha256':hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest(),
          'note':'No inherited budget, API key, experience registry or experimental results.'}
    if design!='legacy_additive_v1':plan['design']=design
    out.mkdir(parents=True)
    for arm,cfg in cfgs.items():(out/(arm+'.json')).write_text(json.dumps(cfg,indent=2),encoding='utf-8')
    (out/'plan.json').write_text(json.dumps(plan,indent=2),encoding='utf-8')
    return plan


def verify_prepared(directory):
    """Check source/config parity before any future caller enables live use."""
    out=Path(directory)
    plan=json.loads((out/'plan.json').read_text(encoding='utf-8'))
    source=Path(__file__).resolve().parents[1]
    actual={name:hashlib.sha256((source/name).read_bytes()).hexdigest() for name in plan['source_files']}
    if actual!=plan['source_files']:raise ValueError('prepared source lock drift')
    if hashlib.sha256(json.dumps(actual,sort_keys=True).encode()).hexdigest()!=plan['source_sha256']:
        raise ValueError('invalid source lock')
    configs=[]
    for arm in ARMS:
        config=validate_config(json.loads((out/(arm+'.json')).read_text(encoding='utf-8')))
        if config['arm']!=arm:raise ValueError('arm file/name mismatch')
        configs.append(config)
    for key in ('model','reasoning_effort','limits','graph','validation_tasks','task_manifest'):
        if any(c[key]!=configs[0][key] for c in configs):raise ValueError('cross-arm drift: '+key)
    if any(c.get('design','legacy_additive_v1')!=plan.get('design','legacy_additive_v1') for c in configs):
        raise ValueError('cross-arm experiment design drift')
    if any(c['allow_live'] for c in configs) or plan['allow_live']:
        raise ValueError('prepared artifact must remain disabled')
    if plan['model']!=configs[0]['model']:raise ValueError('model differs from frozen plan')
    if freeze_tasks(plan['tasks']) != configs[0]['task_manifest']:
        raise ValueError('task contents differ from frozen plan')
    return plan


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True)
    parser.add_argument('--model',required=True)
    parser.add_argument('--tasks',help='Optional frozen JSON task list with task_id/split/instruction')
    parser.add_argument('--design',choices=['legacy_additive_v1','solver_seed_v1'],default='solver_seed_v1')
    args=parser.parse_args()
    tasks=json.loads(Path(args.tasks).read_text(encoding='utf-8')) if args.tasks else None
    print(json.dumps(prepare(args.output,args.model,tasks=tasks,design=args.design),indent=2))
