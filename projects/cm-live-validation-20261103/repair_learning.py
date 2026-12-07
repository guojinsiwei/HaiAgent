"""Resume the single schema repair from settled genuine reflection artifacts."""
from pathlib import Path
import json,sys

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'runtime-r3/yz_source'))
from python.collaboration_learning import repair_failed_learning

directory=ROOT/'learning-r2'
cfg=json.loads((directory/'run-config.json').read_bytes())
source=json.loads((directory/'collaboration-learning/source.json').read_bytes())
cfg['task_id']=source['taskId']
cfg['collaboration_learning']['registry_dir']=str(ROOT/'registry-r3')
assert cfg['budget_cny']==1.5
assert cfg['shared_budget']['total_limit_cny']==10
assert cfg['shared_budget']['bucket_limit_cny']==1.5
result=repair_failed_learning(cfg,directory,
    node='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin/node')
(ROOT/'learning-repair-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(result,ensure_ascii=False))
