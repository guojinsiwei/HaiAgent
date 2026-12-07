from pathlib import Path
import json
r=Path('/data/share/lizh639/server-experiment-patrol-20261110/zhb-http-repair-20261112')
print(json.dumps({n:(r/n).read_text() for n in ['SHADOW-VERIFY.json','DEPLOYMENT.json','RESUME-LAUNCH.json']}))
