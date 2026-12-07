"""Stage the exact tested worker; never text-patch or overwrite a live campaign."""
from pathlib import Path
import argparse,hashlib,json,shutil
P=Path(__file__).resolve().parents[1]
def stage(destination):
    destination=Path(destination).resolve()
    destination.mkdir(parents=True,exist_ok=False)
    source=P/'integrations/webarena_verified/web_worker.py'
    target=destination/'web_worker.py'
    shutil.copy2(source,target)
    assert source.read_bytes()==target.read_bytes()
    manifest={'source':str(source),'worker_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
              'reliable_evidence':True,'hld_critic':True,'gui_sync':{'enabled':True,'keyframes':True},
              'model_calls':0,'deployment':'staged_only','critic_backend':'agent_eval_refine_km',
              'upstream_critic_commit':'0eef6eba80d91d99d99133c319f464d7adf47abe'}
    (destination/'worker-manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    return manifest
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('destination');args=parser.parse_args()
    print(json.dumps(stage(args.destination),indent=2))
