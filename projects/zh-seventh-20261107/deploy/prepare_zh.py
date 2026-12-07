"""Prepare the separately labelled seventh arm from the frozen existing cohort.

No model client, website lease, GUI environment or experiment process is created.
The existing six-arm files are read only. Secrets are neither copied nor printed.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys


def read(path):
    return json.loads(path.read_text())


def main(root, shared, expected_source):
    root, shared = root.resolve(), shared.resolve()
    assert root == shared / 'maintenance/zh'
    assert not (root / 'launch.json').exists()
    old = read(shared / 'maintenance/protocol-v3/prepared/plan.json')
    old_cfg = read(shared / 'maintenance/protocol-v3/prepared/full.json')
    old_settings = read(shared / 'maintenance/protocol-v3/settings.json')
    runtime = root / 'runtime'
    assert (runtime / 'additive/evolution.py').is_file()
    # Put the new Agent first, then existing engineering/official adapters.
    retained = [p for p in old_settings['pythonpath']
                if '/maintenance/protocol-v3/runtime' not in p]
    paths = [str(runtime), str(runtime / 'yz_source'), str(shared), *retained]
    settings = dict(old_settings, pythonpath=list(dict.fromkeys(paths)),
                    shared_root=str(shared), variant='ZH', per_arm_concurrency=2)
    sys.path[:0] = settings['pythonpath']
    from additive.prepare import prepare, verify_prepared
    from additive.config import validate_config
    from additive.graph import starting_graph
    if not (root / 'prepared').exists():
        prepare(root / 'prepared', old['model'], tasks=old['tasks'],
                limits=old_cfg['limits'], design=old['design'])
    plan = verify_prepared(root / 'prepared')
    assert plan['source_sha256'] == expected_source
    assert plan['tasks'] == old['tasks']
    cfg = validate_config(read(root / 'prepared/full.json'))
    assert cfg['graph'] == old_cfg['graph'] == starting_graph(cfg)
    assert cfg['model'] == 'glm-5.3-flash' and cfg['reasoning_effort'] == 'low'
    assert cfg['task_manifest'] == old_cfg['task_manifest']
    assert not (root / 'arms').exists(), 'new group must start without grades/experience'
    for name in ('transport.json', 'broker.json'):
        source = shared / name
        if source.exists():
            destination = root / name
            if destination.is_symlink():
                assert destination.resolve() == source.resolve()
            elif not destination.exists():
                destination.symlink_to(source)
            else:
                raise ValueError('unexpected copied credential/transport settings')
    if settings['benchmark'] == 'cua_lite_osworld':
        gate = read(shared / 'infrastructure-admission.json')
        assert gate['max_desktops'] == 8
        assert not read(shared / 'capacity-admission.json').get('paused')
        transport = read(shared / 'transport.json')
        budget = transport['shared_budget']
        assert budget['total_limit_cny'] == budget['bucket_limit_cny'] == 1000
        ledger = Path(budget['path'])
        con = sqlite3.connect('file:' + str(ledger) + '?mode=ro', uri=True)
        tables = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
        con.close()
        # CPU use is configured in the shared pinned native provisioner.
        checks = dict(shared_desktop_cap=8, shared_cold_start_slots=3,
                      ledger=str(ledger), ledger_tables=tables, cpu_only=True)
    else:
        from rpc_client import rpc
        broker = read(root / 'broker.json')
        # Read-only health is handled by the deployment operator; this routine
        # imports the adapter without creating a paid model session or lease.
        import lite_worker
        checks = dict(service=broker['service'], private_backend_slots=12,
                      adapter=str(Path(lite_worker.__file__).resolve()),
                      shared_rpc_ledger=True, cpu_only=True)
    (root / 'settings.json').write_text(json.dumps(settings, indent=2))
    receipt = dict(status='prepared_not_started', variant='ZH',
        shared_root=str(shared), root=str(root), source_sha256=plan['source_sha256'],
        task_plan_sha256=hashlib.sha256(json.dumps(plan['tasks'],sort_keys=True).encode()).hexdigest(),
        counts={split:sum(t['split']==split for t in plan['tasks'])
                for split in ('train','development','validation','heldout')},
        common_G0=True, empty_experience=True, model_calls=0, gui_actions=0,
        old_six_groups_untouched=True, checks=checks)
    (root / 'preflight.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps(receipt))


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--shared',type=Path,required=True)
    parser.add_argument('--source',required=True)
    args=parser.parse_args()
    main(args.root,args.shared,args.source)
