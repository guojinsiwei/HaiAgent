"""Read-only compact diagnostics for this deployment's preflights."""
import json,time
from pathlib import Path
R=Path(__file__).resolve().parent
rows=[]
for folder in [R/'preflights',R/'environments/webarena_verified/preflights',R/'environments/androidworld/preflight']:
    if not folder.exists():continue
    for p in folder.rglob('*.json'):
        if p.name not in {'runtime-preflight.json','worker-status.json','deployment.json','receipt.json','result.json'}:continue
        try:v=json.loads(p.read_text())
        except (OSError,ValueError):continue
        rows.append(dict(path=str(p.relative_to(R)),age_seconds=round(time.time()-p.stat().st_mtime),
            values={k:v[k] for k in ['passed','stage','status','error','live_model_calls','model_calls','official_score','runtime_version'] if k in v}))
print(json.dumps(rows,indent=2))
