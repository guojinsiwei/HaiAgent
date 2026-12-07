from pathlib import Path
import json
R=Path(__file__).resolve().parent
(R/'USER-STOP.json').write_text(json.dumps({'reason':'engineering pause after role output cap mismatch; finish in-flight accounting, do not dispatch another task'}))
cfg=json.loads((R/'task-1/config.json').read_bytes())
print(json.dumps({k:v for k,v in cfg.items() if 'token' in k.lower() and not any(s in k.lower() for s in ('key','secret','auth'))}))
