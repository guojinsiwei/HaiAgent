"""Freeze one real terminal trajectory, disjoint from predeclared evaluation cases."""
import hashlib
import json
import shutil
from pathlib import Path

ROOT=Path(__file__).resolve().parent
SOURCE=ROOT.parent/'yz-log-review-20261030/snapshot/attempts/kam-yz-engineering-rerun-20261029/webarena_verified/160'
out=ROOT/'training-source'
out.mkdir(exist_ok=True)
snapshot=json.loads((SOURCE/'controller.json').read_bytes())
assert snapshot['taskId'] not in ('455','376','webarena-455','webarena-376','a4d98375-215b-4a4d-aee9-3d4370fccc41')
assert snapshot['halted'] and any(e.get('type')=='halt' and e.get('reason')==snapshot['halted'] for e in snapshot['events'])
files={}
for name in ('controller.json','config.json','agent.jsonl'):
    dst=out/name
    if dst.exists():assert dst.read_bytes()==(SOURCE/name).read_bytes()
    else:shutil.copyfile(SOURCE/name,dst)
    files[name]=hashlib.sha256(dst.read_bytes()).hexdigest()
manifest={'source':str(SOURCE),'task_id':snapshot['taskId'],'files':files,
    'selection':'completed search/navigation trajectory with accepted Planner/Monitor events and route correction; distinct from all evaluation identities',
    'historical_halt_is_not_official_success':True,'historical_scores_not_supplied':True,
    'no_original_trajectory_reexecution':True}
(out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps({'task_id':snapshot['taskId'],'files':len(files),'unchanged_source':True}))
