"""Prepare NEW independent admission pools. Does not launch or kill any job."""
import argparse,json
from pathlib import Path


def prepare(root,model_limit=12,controller_limit=4):
    root=Path(root).resolve()
    for limit in (model_limit,controller_limit):
        if type(limit) is not int or not 1<=limit<=32:raise ValueError('Concurrency must be 1..32')
    root.mkdir(parents=True,exist_ok=False)
    for name,limit in [('model',model_limit),('controller',controller_limit)]:
        pool=root/name;pool.mkdir()
        (pool/'settings.json').write_text(json.dumps({'max_inflight':limit}))
        (pool/'health.json').write_text('{}')
        for i in range(32):(pool/f'slot-{i}.lock').touch()
    overlay={'transport_gate_directory':str(root/'model'),'controller_gate_directory':str(root/'controller')}
    (root/'runtime-overlay.json').write_text(json.dumps(overlay,indent=2))
    return overlay


def audit(environment_target,environment_active,model_target,controller_target):
    return dict(environment_target=environment_target,environment_active=environment_active,
                new_environment_slots=max(0,environment_target-environment_active),
                draining=environment_active>environment_target,kill_existing=False,
                model_target=model_target,controller_startup_target=controller_target)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--directory',required=True)
    parser.add_argument('--models',type=int,default=12);parser.add_argument('--controllers',type=int,default=4)
    args=parser.parse_args();print(json.dumps(prepare(args.directory,args.models,args.controllers)))
