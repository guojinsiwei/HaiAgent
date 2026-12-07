"""Prepare an isolated stopped deployment. No model calls and no browser launches."""
from pathlib import Path
import json,subprocess,sys

ROOT=Path(__file__).resolve().parent
EXPECTED=Path('/data/share/lizh639/jz-live-validation-20261104/miniwob-online-20261105')
BASE=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
if ROOT!=EXPECTED:raise ValueError('wrong deployment directory')
sys.path.insert(0,str(ROOT/'runtime/ablation/online'))
from plan import ARMS,build_manifest,encoded,remaining,sha


def save(path,value):path.write_bytes(encoded(value))


def main():
    if (ROOT/'plan.json').exists():raise ValueError('deployment already initialized; no overwrite')
    old=ROOT.parent/'miniwob-ablation-100-20261105'
    if not (old/'STOPPED-BY-USER.json').is_file():raise ValueError('previous experiment stop evidence required')
    budget=remaining(old/'budget.sqlite')
    node=str(BASE/'.venv/bin/node')
    def cli(*args):return json.loads(subprocess.check_output([node,str(ROOT/'runtime/cli.mjs'),*args],text=True))
    manifest=build_manifest();save(ROOT/'manifest.json',manifest)
    cfg=json.loads((ROOT.parent/'fast-batch-20261105/model-config-r2.json').read_bytes())
    for key in ('api_key','provider_key_file','collaboration_registry','collaboration_evolution','collaboration_source_sha256'):
        cfg.pop(key,None)
    cfg.update(allow_live=False,collaboration_learning={'enabled':False})
    save(ROOT/'base-config.json',cfg)
    lock=cli('lock');save(ROOT/'runtime-lock.json',lock)
    initial=[]
    for arm in ARMS:
        armroot=ROOT/'arms'/arm;armroot.mkdir(parents=True,exist_ok=False)
        cli('init','--registry',str(armroot/'registry'),'--main-workflow','yes')
        current=cli('runtime-config','--registry',str(armroot/'registry'),'--mode','enforce')
        if current['config']['experiences']:raise ValueError('initial registry is not empty')
        initial.append(current['config']);save(armroot/'initial.json',current)
    if any(config!=initial[0] for config in initial):raise ValueError('initial workflows differ')
    for kind in ('transport','controller'):
        directory=ROOT/'control'/kind;directory.mkdir(parents=True)
        save(directory/'settings.json',{'max_inflight':4});save(directory/'health.json',{'consecutive_failures':0,'retry_at':0})
        for i in range(4):(directory/f'slot-{i}.lock').touch()
    plan={'schema_version':1,'runtime':str(ROOT/'runtime'),'runtime_sha256':lock['sha256'],
        'assets':str(ROOT.parent/'miniwob-20261105'),'python':str(BASE/'.venv/bin/python'),
        'node':node,'osworld':str(BASE/'OSWorld'),'manifest_sha256':sha(manifest),'base_config_sha256':sha(cfg),
        'shared_budget':{'path':str(old/'budget.sqlite'),'bucket':'ablation','total_limit_cny':100,'bucket_limit_cny':100},
        'default_allow_live':False,'autostart':False,'old_results_included':False}
    save(ROOT/'plan.json',plan)
    save(ROOT/'authorization.json',{'source':'User requested online redesign/deployment and stopping all running experiments',
        'total_ceiling_cny':100,'budget_policy':'existing ablation ledger, including historical settled and unresolved reservations',
        'old_ledger':str(old/'budget.sqlite'),'new_spending_authorized_by_deployment':False,'autostart':False})
    save(ROOT/'USER-STOP.json',{'reason':'Deployed stopped as requested; no automatic start','api_calls':0})
    result=subprocess.check_output([plan['python'],str(ROOT/'runtime/ablation/online/run.py'),'preflight',str(ROOT)],text=True)
    save(ROOT/'preflight.json',json.loads(result))
    save(ROOT/'STATUS.json',{'status':'deployed_stopped','arms':4,'per_arm':100,'workers':4,
        'batch_size':10,'learning_boundaries':9,'api_calls_this_deployment':0,'gui_actions_this_deployment':0,
        'runtime_sha256':lock['sha256'],'existing_budget':budget,'autostart':False})
    print((ROOT/'STATUS.json').read_text())


if __name__=='__main__':main()
