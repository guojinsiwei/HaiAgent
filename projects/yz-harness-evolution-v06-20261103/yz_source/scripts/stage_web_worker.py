"""Stage the exact tested worker; never text-patch or overwrite a live campaign."""
from pathlib import Path
import argparse,hashlib,json,shutil
P=Path(__file__).resolve().parents[1]
def stage(destination):
    destination=Path(destination).resolve()
    destination.mkdir(parents=True,exist_ok=False)
    source=P/'integrations/webarena_verified/web_worker.py'
    files={}
    for name in ['web_worker.py','browser_evidence.py','shopping_login.py']:
        original=source.parent/name;target=destination/name
        shutil.copy2(original,target)
        assert original.read_bytes()==target.read_bytes()
        files[name]=hashlib.sha256(target.read_bytes()).hexdigest()
    manifest={'source':str(source),'worker_sha256':files['web_worker.py'],'files':files,
              'version':json.loads((P/'package.json').read_text(encoding='utf-8'))['version'],
              'required_existing_harness':['environments.py','action_bridge.py','runtime_preflight.py','web_cleanup.py'],
              'required_host_integration':['shopping_admin base/start URLs include /admin',
                'evidence-config.json contains evaluation-only form IDs, never expected form values',
                'inherit existing task limits, account ledger and shared request/controller gates'],
              'reliable_evidence':True,'hld_critic':True,'gui_sync':{'enabled':True,'keyframes':True},
              'model_calls':0,'deployment':'staged_only','critic_backend':'agent_eval_refine_km',
              'upstream_critic_commit':'0eef6eba80d91d99d99133c319f464d7adf47abe'}
    (destination/'worker-manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    return manifest
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('destination');args=parser.parse_args()
    print(json.dumps(stage(args.destination),indent=2))
