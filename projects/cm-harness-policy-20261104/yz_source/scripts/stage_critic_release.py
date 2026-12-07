"""Build a new local release from an existing authorized runtime configuration.
No SSH, model request, queue change, or paid run is performed.
"""
import argparse,hashlib,json,shutil,sys
from pathlib import Path
P=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(P))
from python.runtime_policy import stability_profile
UPDATES=dict(critic_backend='agent_eval_refine_km',hld_critic=True,reliable_evidence=True,
    planner_contract=True,active_verification=True,adaptive_recovery=True,structured_context=True,route_execution=True,hld_controls=True)

def stage(destination,config_file,stability=False):
    destination=Path(destination).resolve();config_file=Path(config_file).resolve()
    if destination==P or destination.is_relative_to(P):raise ValueError('Release must be outside its source tree')
    cfg=json.loads(config_file.read_text(encoding='utf-8-sig'))
    if cfg.get('mode','suz')!='suz':raise ValueError('Never replace a baseline configuration with KM')
    if not cfg.get('solver_model') or not cfg.get('role_model'):raise ValueError('Explicit existing model configuration required')
    before=dict(cfg);cfg.update(UPDATES)
    if stability:cfg=stability_profile(cfg)
    cfg.setdefault('context_max_chars',24000);cfg.setdefault('context_memory_chars',8000)
    cfg['gui_sync']={**cfg.get('gui_sync',{}),'enabled':True,'keyframes':True}
    destination.mkdir(parents=True,exist_ok=False)
    for name in ['src','python','vendor','frozen-hld-v8','integrations']:
        shutil.copytree(P/name,destination/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for name in ['package.json','THIRD_PARTY_NOTICES.txt','agent-eval-source-lock.json']:
        shutil.copy2(P/name,destination/name)
    (destination/'model-config.json').write_text(json.dumps(cfg,ensure_ascii=False,indent=2),encoding='utf-8')
    changed=sorted(k for k in set(cfg)|set(before) if cfg.get(k)!=before.get(k))
    files={x.relative_to(destination).as_posix():hashlib.sha256(x.read_bytes()).hexdigest()
           for x in sorted(destination.rglob('*')) if x.is_file()}
    manifest={'state':'staged_only','model_calls':0,'gpu_used':False,'changed_config_fields':changed,
        'budget_models_and_task_limits':'inherited verbatim',
        'operational_policy':'stability_profile' if stability else 'inherited', 'files':files}
    (destination/'release-manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    return {'directory':str(destination),'state':'staged_only','files':len(files),'changed_config_fields':changed}

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--config',required=True);parser.add_argument('--destination',required=True)
    parser.add_argument('--stability',action='store_true',help='Apply tested operational waits and GLM billing reservation profile')
    args=parser.parse_args();print(json.dumps(stage(args.destination,args.config,args.stability)))
