"""Continue one quiesced arm using the pinned official OSWorld integration."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import sys


def main(root, arm, stage):
    sys.path[:0]=[str(stage/'runtime'),str(stage/'runtime/yz_source'),str(stage/'OSWorld-official')]
    from additive.launch import config_for, cpu_factory, transport, write
    from additive.client import MeteredModelClient
    from additive.evolution import Registry
    from additive.experiment import EpisodeEvaluator,run_training_stream,run_heldout
    from additive.prepare import verify_prepared
    plan=verify_prepared(stage/'prepared')
    armroot=root/'arms'/arm
    lock=(armroot/'official-resume.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    stop=lambda:(root/'USER-STOP.json').exists()
    if stop():raise RuntimeError('user_stop')
    launch=json.loads((root/'launch.json').read_text());old=launch['workers'][arm]
    proc=Path('/proc')/str(old)/'stat'
    if old!=os.getpid() and proc.exists() and proc.read_text().split(') ')[1][0]!='Z':
        raise RuntimeError('another worker still active')
    cfg=config_for(root,arm)
    expected=json.loads((stage/'prepared'/(arm+'.json')).read_text());expected['allow_live']=True
    if cfg!=expected:raise RuntimeError('frozen arm/config mismatch')
    with sqlite3.connect('file:'+str(root/'budget.sqlite')+'?mode=ro',uri=True) as db:
        limits=dict(db.execute('select name,amount from limits'))
    budget=limits['total']
    if budget!=limits['bucket:six-qwen'] or not 0<budget<=1000:raise RuntimeError('ledger limits disagree')
    key=Path('/data/share/lizh639/.runtime-secrets/taotoken-backup-20261028.key')
    def clients(directory,purpose):return MeteredModelClient(cfg,transport(root,budget,key),directory)
    clients.live=True
    provider=json.loads((stage/'official-pin.json').read_text())
    environments=cpu_factory(stage/'OSWorld-official',root,provider_sha256=provider['provider_sha256'])
    tasks=plan['tasks'];train=[t for t in tasks if t['split']=='train']
    evaluator=None
    if cfg['features']['task_memory']:
        evaluator=EpisodeEvaluator(cfg,[t for t in tasks if t['split'] in ('development','validation')],
                    armroot/('evaluation-official-'+plan['source_sha256'][:12]),clients,environments,stop_requested=stop)
    write(armroot/'official-runtime.json',{'pid':os.getpid(),'source_sha256':plan['source_sha256'],
          'upstream_commit':provider['upstream_commit'],'environment':str(stage/'OSWorld-official'),
          'phase':'starting','prior_results':len(json.loads((armroot/'train/status.json').read_text())['results'])})
    report=run_training_stream(cfg,train,armroot/'train',clients,environments,evaluator=evaluator,
             stop_requested=stop,resume=True,
             stop_at_boundary=lambda:(armroot/'HANDOVER-REQUEST.json').exists())
    if report['status']=='completed' and not stop():
        registry=Registry(armroot/'train/registry',cfg)
        run_heldout(cfg,[t for t in tasks if t['split']=='heldout'],armroot/'heldout',clients,environments,
                    registry=registry,stop_requested=stop)
    write(armroot/'official-worker-exit.json',{'pid':os.getpid(),'status':report['status']})


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--stage',type=Path,required=True);parser.add_argument('--arm',required=True)
    args=parser.parse_args();main(args.root,args.arm,args.stage)
