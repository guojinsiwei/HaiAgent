"""Prepare a fresh ZH-v3 cohort using existing task/model/budget infrastructure."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys


def read(p):return json.loads(p.read_text())
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=True,indent=2))


def main(root, expected):
    root=Path(root).resolve();shared=root.parent.parent;old=root.parent/'zh'
    assert root.name=='zh-v3' and old.is_dir()
    assert not (root/'arms').exists() and not (root/'launch.json').exists()
    settings=read(old/'settings-r2.json') if (old/'settings-r2.json').exists() else read(old/'settings.json')
    oldplan=read(old/'prepared-r2/plan.json')
    oldcfg=read(old/'prepared-r2/full.json')
    retained=[p for p in settings['pythonpath'] if '/maintenance/zh/' not in p]
    settings.update(pythonpath=[str(root/'runtime'),str(root/'runtime/yz_source'),*retained],
                    variant='ZH',revision='v3',learning_every=4,shared_root=str(shared))
    sys.path[:0]=settings['pythonpath']
    from additive.prepare import prepare,verify_prepared
    from additive.evolution import ZH_RELEASE_POLICY
    from additive.graph import solver_seed_graph
    plan=prepare(root/'prepared',oldplan['model'],tasks=oldplan['tasks'],limits=oldcfg['limits'],design=oldplan['design'])
    assert verify_prepared(root/'prepared')['source_sha256']==expected
    assert plan['learning_every']==4
    assert plan['tasks']==oldplan['tasks']
    cfg=read(root/'prepared/full.json')
    assert cfg['graph']==oldcfg['graph']==solver_seed_graph()
    assert cfg['model']=='glm-5.3-flash' and cfg['reasoning_effort']=='low'
    for name in ('broker.json','transport.json'):
        p=shared/name
        if p.exists():(root/name).symlink_to(p)
    helper=old/'maintenance/engineering-replay-v1/engineering_recovery.py'
    assert helper.is_file()
    shutil.copy2(helper,root/'engineering_recovery.py')
    write(root/'settings.json',settings)
    receipt=dict(status='prepared_not_started',source_sha256=expected,variant='ZH',revision='v3',
        same_frozen_tasks=True,common_G0=True,empty_registry=True,old_root=str(old),new_root=str(root),
        learning_every=4,release_policy=ZH_RELEASE_POLICY,shared_budget_unchanged=True,
        counts={s:sum(t['split']==s for t in plan['tasks']) for s in ('train','development','validation','heldout')})
    write(root/'preflight.json',receipt)
    print(json.dumps(receipt))


if __name__=='__main__':main(*sys.argv[1:])
