"""Prepare three fresh streams; keep the original control and shared budget."""
from pathlib import Path
import json,subprocess,sys,time

ROOT=Path(__file__).resolve().parent
OLD=ROOT.parent/'miniwob-online-20261105'
EXPECTED=Path('/data/share/lizh639/jz-live-validation-20261104/miniwob-restart-20261106')
ARMS=('full','without_local','without_task')

def read(p):return json.loads(p.read_bytes())
def main():
    if ROOT!=EXPECTED or (ROOT/'plan.json').exists():raise ValueError('unexpected or already initialized destination')
    sys.path.insert(0,str(ROOT/'runtime/ablation/online'))
    from plan import encoded,sha
    from stream_runner import accounting
    save=lambda path,value:path.write_bytes(encoded(value))
    oldplan=read(OLD/'plan.json');invalidation=read(OLD/'restart-invalidation-20261106.json')
    if invalidation['stage']!='invalidated' or set(invalidation['invalidated_arms'])!=set(ARMS):raise ValueError('old invalidation missing')
    shared=dict(oldplan['shared_budget'],total_limit_cny=300,bucket_limit_cny=300)
    before=accounting(shared)
    manifest=read(OLD/'manifest-300.json');original=read(OLD/'manifest.json');base=read(OLD/'base-config.json')
    save(ROOT/'manifest.json',original);save(ROOT/'manifest-300.json',manifest);save(ROOT/'base-config.json',base)
    node=oldplan['node']
    def cli(*args):return json.loads(subprocess.check_output([node,str(ROOT/'runtime/cli.mjs'),*args],text=True))
    lock=cli('lock');save(ROOT/'runtime-lock.json',lock)
    initial=[]
    for arm in ARMS:
        d=ROOT/'arms'/arm;d.mkdir(parents=True,exist_ok=False)
        cli('init','--registry',str(d/'registry'),'--main-workflow','yes')
        cfg=cli('runtime-config','--registry',str(d/'registry'),'--mode','enforce')
        if cfg['config']['experiences']:raise ValueError('nonempty new registry')
        initial.append(cfg['config']);save(d/'initial.json',cfg)
    control=read(OLD/'arms/without_collaboration/initial.json')['config']
    if any(c!=control for c in initial):raise ValueError('initial graph differs from retained control')
    for kind in ('transport','controller'):
        d=ROOT/'control'/kind;d.mkdir(parents=True)
        save(d/'settings.json',{'max_inflight':8});save(d/'health.json',{'consecutive_failures':0,'retry_at':0})
        for i in range(8):(d/f'slot-{i}.lock').touch()
    plan={**oldplan,'runtime':str(ROOT/'runtime'),'runtime_sha256':lock['sha256'],
        'manifest_sha256':sha(original),'execution_manifest':'manifest-300.json',
        'execution_manifest_sha256':sha(manifest),'base_config_sha256':sha(base),'shared_budget':shared,
        'selected_arms':list(ARMS),'retained_control_root':str(OLD),'autostart':False,'default_allow_live':False}
    save(ROOT/'plan.json',plan)
    save(ROOT/'authorization.json',{'approved':True,'date':'2026-11-06',
        'instruction':'修复覆盖不足，部署新版消融；旧组仅保留去协作经验组',
        'total_ceiling_cny':300,'per_arm':300,'shared_ledger':shared['path'],
        'prior_spend_and_reservations_preserved':True,'invalidated_old_arms':list(ARMS),
        'retained_control':'without_collaboration','fresh_groups_start_empty':True})
    save(ROOT/'result-sources.json',{'arms':{**{a:str(ROOT/'arms'/a) for a in ARMS},
        'without_collaboration':str(OLD/'arms/without_collaboration')},
        'control_uses_original_frozen_learning_code':True,'excluded_results':{a:len(invalidation['prior_statuses'][a]['results']) for a in ARMS},
        'comparison_note':'Retained control keeps its original code and learning settings; report this version difference with ablation results.'})
    result={'status':'prepared','runtime_sha256':lock['sha256'],'initial_arms':list(ARMS),
        'retained_control_completed':len(read(OLD/'arms/without_collaboration/status.json')['results']),
        'budget_before':before,'budget_after':accounting(shared),'api_calls_preparation':0,'time':time.time()}
    save(ROOT/'deployment.json',result);print(json.dumps(result))

if __name__=='__main__':main()
